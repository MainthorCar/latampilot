#!/usr/bin/env python3
import time
import numpy as np

import openpilot.cereal.messaging as messaging
from opendbc.car.interfaces import ACCEL_MIN, ACCEL_MAX
from openpilot.common.constants import CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.hardware import KA2
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.controls.lib.accel_boost import AccelBoost
from openpilot.selfdrive.controls.lib.curve_speed import CurveSpeed
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.t1_curvas import FrenoCurva, curvas_activo
from openpilot.selfdrive.controls.lib.t1_mando import T1Mando, mando_activo
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc, LongitudinalPlanSource
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N, get_accel_from_plan, plan_should_stop, should_stop
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX, V_CRUISE_UNSET
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.nav.nav_longitudinal import nav_turn_speed_ceiling

J_CRUISE_VALS = [1.6, 1.2, 0.8, 0.6]
J_CRUISE_BP = [0., 10.0, 25., 40.]
A_CRUISE_MIN = -0.5
A_FORCE_DECEL_MIN = -1.2  # unresponsive driver, soft disable
CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]

# capa Kommu (bukapilot): "freno por peligro". Si el auto de adelante se acerca rapido
# (vRel = v_lead - v_ego <= -3 m/s; suelta en -1,5 m/s) no se deja acelerar y se baja la
# aceleracion pedida hasta DANGER_DECEL_VEGO_V. En bukapilot esos valores son 0: no frena
# de mas, solo corta la aceleracion. BrakeMagGain (app, 0-100 %) lo multiplica.
DANGER_VREL_ON_MPS = 3.0
DANGER_VREL_OFF_MPS = 1.5
DANGER_DECEL_VEGO_BP = [0.0, 10.0]
DANGER_DECEL_VEGO_V = [-0.0, -0.0]
DANGER_DECEL_RAMP_RATE = 1.0  # m/s^3
DANGER_HOLD_SECONDS = 0.2
BRAKE_MAG_GAIN_MAX_PCT = 100
BRAKE_MAG_GAIN_STEP_PCT = 10


def read_brake_mag_gain_pct(params: Params) -> int:
  raw = params.get("BrakeMagGain")
  try:
    if (val := float(raw or "0")) < 0 or val > BRAKE_MAG_GAIN_MAX_PCT:
      raise ValueError
    val = int(round(val / BRAKE_MAG_GAIN_STEP_PCT)) * BRAKE_MAG_GAIN_STEP_PCT
  except (TypeError, ValueError):
    cloudlog.warning("BrakeMagGain invalid (%r), resetting to 0", raw)
    val = 0
  if (stored := str(int(val))) != raw:
    params.put("BrakeMagGain", stored)
  return int(val)


def get_cruise_accel(v_cruise, v_ego, a_cruise_prev, a_target_prev, dt, a_min=A_CRUISE_MIN):
  target_accel = np.clip(v_cruise - v_ego, a_min, ACCEL_MAX)
  j_cruise = np.interp(v_ego, J_CRUISE_BP, J_CRUISE_VALS)
  target_accel = float(np.clip(target_accel, min(a_cruise_prev, a_target_prev) - j_cruise * dt, a_cruise_prev + j_cruise * dt))

  return target_accel


class LongitudinalPlanner:
  def __init__(self, CP, init_v=0.0, init_a=0.0, dt=DT_MDL):
    self.CP = CP
    self.mpc = LongitudinalMpc(dt=dt)
    self.fcw = False
    self.dt = dt
    self.accel_boost = AccelBoost()
    self.curve_speed = CurveSpeed(dt)
    self.t1_mando = T1Mando(dt) if mando_activo(CP) else None  # capa Kommu: T1 MANDO 19-12
    self.t1_freno_curva = FrenoCurva(dt) if curvas_activo(CP) else None  # capa Kommu: T1 CURVAS 19-12

    self.v_desired_filter = FirstOrderFilter(init_v, 2.0, self.dt)
    self.a_cruise = init_a
    self.output_a_target = init_a
    self.output_should_stop = False

    self.v_desired_trajectory = np.zeros(CONTROL_N)
    self.a_desired_trajectory = np.zeros(CONTROL_N)
    self.j_desired_trajectory = np.zeros(CONTROL_N)

    # capa Kommu
    self.params = Params()
    self.danger_override_active = False
    self._danger_hold_until_t = 0.0
    self._danger_decel_cmd = ACCEL_MAX
    self._last_nav_log_key: tuple | None = None

  def update(self, sm):
    v_ego = sm['carState'].vEgo
    personality = sm['selfdriveState'].personality
    v_cruise_kph = min(sm['carState'].vCruise, V_CRUISE_MAX)
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    # capa Kommu: con ruta cargada, bajar la velocidad antes de los giros
    if self.CP.openpilotLongitudinalControl:
      v_cruise_before_nav = v_cruise
      v_cruise = nav_turn_speed_ceiling(v_cruise, float(self.CP.minSteerSpeed or 0.0))
      nav_applied = v_cruise + 0.05 < v_cruise_before_nav
      key = (round(v_cruise, 1), int(nav_applied))
      if key != self._last_nav_log_key and (nav_applied or (self._last_nav_log_key or (0, 0))[1]):
        cloudlog.warning(f"speed_final_mps={v_cruise:.2f} source={'nav' if nav_applied else 'none'} "
                         f"cruise_before_nav_mps={v_cruise_before_nav:.2f} v_ego={v_ego:.2f}")
        self._last_nav_log_key = key
    a_cruise_min = A_CRUISE_MIN
    if sm['controlsState'].forceDecel:
      v_cruise = 0.0
      a_cruise_min = A_FORCE_DECEL_MIN

    long_control_off = sm['controlsState'].longControlState == LongCtrlState.off

    # Reset current state when not engaged, or user is controlling the speed
    reset_state = long_control_off if self.CP.openpilotLongitudinalControl else not sm['selfdriveState'].enabled
    # PCM cruise speed may be updated a few cycles later, check if initialized
    v_cruise_initialized = sm['carState'].vCruise != V_CRUISE_UNSET
    reset_state = reset_state or not v_cruise_initialized

    if reset_state:
      self.v_desired_filter.x = v_ego
      self.output_a_target = np.clip(sm['carState'].aEgo, ACCEL_MIN, ACCEL_MAX)
      self.a_cruise = self.output_a_target
      self.accel_boost.reset()
      self.curve_speed.reset()
      if self.t1_mando is not None:
        self.t1_mando.reset()
      if self.t1_freno_curva is not None:
        self.t1_freno_curva.reset()

    # Prevent divergence, smooth in current v_ego
    self.v_desired_filter.x = max(0.0, self.v_desired_filter.update(v_ego))

    # No change cost when user is controlling the speed, or when standstill
    prev_accel_constraint = not (reset_state or sm['carState'].standstill)

    self.mpc.set_weights(prev_accel_constraint, personality=personality)
    if self.CP.openpilotLongitudinalControl:
      self.mpc.set_cur_state(self.v_desired_filter.x, self.output_a_target)
      self.mpc.update(sm['modelV2'], sm['radarState'], personality=personality)
    else:
      self.mpc.set_cur_state(v_ego, sm['carState'].aEgo)
      self.mpc.update(None, sm['radarState'], personality=personality)

    self.v_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.v_solution)
    self.a_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.a_solution)
    self.j_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC[:-1], self.mpc.j_solution)

    # TODO counter is only needed because radar is glitchy, remove once radar is gone
    self.fcw = self.mpc.crash_cnt > 2 and not sm['carState'].standstill
    if self.fcw:
      cloudlog.info("FCW triggered")

    # Save starting point for next iteration
    a_prev = self.output_a_target

    action_t =  self.CP.longitudinalActuatorDelay + DT_MDL
    output_a_target_mpc = get_accel_from_plan(self.v_desired_trajectory, self.a_desired_trajectory, CONTROL_N_T_IDX,
                                              action_t=action_t)
    output_should_stop_mpc = should_stop(v_ego, output_a_target_mpc)
    if KA2 and sm['carState'].cruiseState.standstill:  # capa Kommu: ya detenido, decide el plan
      output_should_stop_mpc = plan_should_stop(self.v_desired_trajectory, CONTROL_N_T_IDX, action_t)
    curve_offset = self.curve_speed.update(sm['modelV2'], sm['vehicleParameters'].roll)
    output_a_target_e2e = sm['modelV2'].action.desiredAcceleration + curve_offset
    output_should_stop_e2e = sm['modelV2'].action.shouldStop

    self.a_cruise = get_cruise_accel(v_cruise, self.v_desired_filter.x, self.a_cruise, self.output_a_target, self.dt, a_cruise_min)
    cruise_should_stop = should_stop(v_ego, self.a_cruise)

    a_modelo = output_a_target_e2e
    output_a_target_e2e = self.accel_boost.update(sm, output_a_target_e2e, curve_offset)
    if self.t1_mando is not None and not reset_state:  # capa Kommu: T1 MANDO 19-12
      output_a_target_e2e = self.t1_mando.autospeed(sm, v_cruise, a_modelo, output_a_target_e2e, curve_offset)
      output_a_target_e2e, output_should_stop_e2e = self.t1_mando.salida(sm, sm['carState'].cruiseState.standstill, output_a_target_e2e,
                                                                         output_should_stop_e2e, output_should_stop_mpc)

    candidates = [(output_a_target_mpc, self.mpc.source, output_should_stop_mpc),
                  (self.a_cruise, LongitudinalPlanSource.cruise, cruise_should_stop),
                  (output_a_target_e2e, LongitudinalPlanSource.e2e, output_should_stop_e2e)]

    output_a_target, self.mpc.source, _ = min(candidates, key=lambda c: c[0])
    self.output_should_stop = any(should_stop for _, _, should_stop in candidates)
    if self.t1_freno_curva is not None and not reset_state:  # capa Kommu: T1 CURVAS 19-12
      a_curva = self.t1_freno_curva.update(sm['modelV2'], v_ego, output_a_target)
      if a_curva is not None:
        output_a_target = min(output_a_target, a_curva)
    output_a_target = self._danger_override(sm, v_ego, output_a_target)
    self.output_a_target = np.clip(output_a_target, ACCEL_MIN, ACCEL_MAX)

    self.v_desired_filter.x = self.v_desired_filter.x + self.dt * (self.output_a_target + a_prev) / 2.0

  def _danger_override(self, sm, v_ego, output_a_target):
    lead = sm['radarState'].leadOne
    v_rel = float(lead.vRel) if lead.present else 0.0
    now_t = time.monotonic()
    was_active = self.danger_override_active
    if (lead.present and v_rel <= -DANGER_VREL_ON_MPS) or (was_active and lead.present and v_rel <= -DANGER_VREL_OFF_MPS):
      self._danger_hold_until_t = now_t + DANGER_HOLD_SECONDS
    self.danger_override_active = now_t < self._danger_hold_until_t

    if not self.danger_override_active:
      self._danger_decel_cmd = ACCEL_MAX
      return output_a_target

    gain = 1.0 + read_brake_mag_gain_pct(self.params) / 100.0
    danger_decel = float(np.interp(v_ego, DANGER_DECEL_VEGO_BP, [v * gain for v in DANGER_DECEL_VEGO_V]))
    if not was_active:
      self._danger_decel_cmd = float(output_a_target)
    self._danger_decel_cmd = max(danger_decel, self._danger_decel_cmd - DANGER_DECEL_RAMP_RATE * gain * self.dt)
    return min(output_a_target, self._danger_decel_cmd)

  def publish(self, sm, pm):
    plan_send = messaging.new_message('longitudinalPlan')

    plan_send.valid = sm.all_checks()

    longitudinalPlan = plan_send.longitudinalPlan
    longitudinalPlan.modelMonoTime = sm.logMonoTime['modelV2']
    longitudinalPlan.processingDelay = (plan_send.logMonoTime - sm.logMonoTime['modelV2']) / 1e9
    longitudinalPlan.solverExecutionTime = self.mpc.solve_time

    longitudinalPlan.speeds = self.v_desired_trajectory.tolist()
    longitudinalPlan.accels = self.a_desired_trajectory.tolist()
    longitudinalPlan.jerks = self.j_desired_trajectory.tolist()

    longitudinalPlan.hasLead = sm['radarState'].leadOne.present or sm['radarState'].leadTwo.present
    longitudinalPlan.longitudinalPlanSource = self.mpc.source
    longitudinalPlan.fcw = self.fcw

    longitudinalPlan.aTarget = float(self.output_a_target)
    longitudinalPlan.shouldStop = bool(self.output_should_stop)
    longitudinalPlan.allowBrake = True
    longitudinalPlan.dangerOverrideActive = bool(self.danger_override_active)  # capa Kommu

    pm.send('longitudinalPlan', plan_send)
