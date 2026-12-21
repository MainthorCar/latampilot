import time

from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.t1_giro import T1Aviso, giro_activo
from openpilot.selfdrive.nav.nav_desire import navigation_desire, navigation_suppresses_alc

LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection

LANE_CHANGE_SPEED_MIN = 20 * CV.MPH_TO_MS
LANE_CHANGE_TIME_MAX = 10.
LANE_CHANGE_START_TIME = 0.5

# capa Kommu (bukapilot): cambio de carril asistido (ALC) con opcion en la app, navegacion
# con ruta del celular y protecciones del KA2. Base: la logica de comma 1.0 de arriba.
ALC_CANCEL_DELAY = 1.75  # s sin volver a empezar despues de cancelar con el guinio
ROAD_EDGE_THRESHOLD = 0.475  # mas alto = ignora bordes de calle poco seguros


_DESIRE_NAMES = {v: k for k, v in log.Desire.schema.enumerants.items()}


def _desire_name(desire) -> str:
  # en 1.0 los enums llegan como numero; en bukapilot como texto
  return desire if isinstance(desire, str) else _DESIRE_NAMES.get(int(desire), str(desire))


def is_road_edge_blinker(md, right_blinker: bool, left_blinker: bool) -> bool:
  """Guinio hacia un borde de calle (sin carril al lado): no se cambia de carril.
  Adaptado de kisapilot via bukapilot. Ningun umbral acierta siempre: el conductor manda."""
  if md is None:
    return False
  left_edge_prob = min(max(1.0 - md.roadEdgeStds[0], 0.0), 1.0)
  right_edge_prob = min(max(1.0 - md.roadEdgeStds[1], 0.0), 1.0)
  left_nearside_prob, right_nearside_prob = md.laneLineProbs[0], md.laneLineProbs[3]

  if right_edge_prob > ROAD_EDGE_THRESHOLD and right_nearside_prob < 0.2 and left_nearside_prob >= right_nearside_prob:
    return right_blinker
  if left_edge_prob > ROAD_EDGE_THRESHOLD and left_nearside_prob < 0.2 and right_nearside_prob >= left_nearside_prob:
    return left_blinker
  return False


class DesireHelper:
  def __init__(self, brand=""):
    self.lane_change_state = LaneChangeState.off
    self.lane_change_direction = LaneChangeDirection.none
    self.lane_change_timer = 0.0
    self.prev_one_blinker = False
    self.prev_steering_pressed = False
    self.steering_pressed = False
    self.desire = log.Desire.none

    # capa Kommu
    self.params = Params()
    self.is_alc_enabled = self.params.get_bool("IsAlcEnabled")
    self.prev_blinker_dir = LaneChangeDirection.none
    self.blinker_below_lane_change_speed = False
    self.last_alc_cancel = 0.0
    self.t1_aviso = T1Aviso() if giro_activo(brand) else None  # T1 GIRO 19-12
    self._last_final_desire_log_key: tuple | None = None

  @staticmethod
  def get_lane_change_direction(CS):
    return LaneChangeDirection.left if CS.leftBlinker else LaneChangeDirection.right

  def update(self, carstate, lateral_active, lane_change_prob, md=None):
    now = time.monotonic()
    v_ego = carstate.vEgo
    left_blinker, right_blinker = carstate.leftBlinker, carstate.rightBlinker
    one_blinker = left_blinker != right_blinker
    below_lane_change_speed = v_ego < LANE_CHANGE_SPEED_MIN
    blinker_dir = LaneChangeDirection.none if not one_blinker else self.get_lane_change_direction(carstate)
    blinker_dir_changed = (self.prev_blinker_dir != LaneChangeDirection.none and
                           blinker_dir != LaneChangeDirection.none and blinker_dir != self.prev_blinker_dir)

    # only count steering presses that start after engaging
    self.steering_pressed = lateral_active and carstate.steeringPressed and (self.steering_pressed or not self.prev_steering_pressed)
    self.prev_steering_pressed = carstate.steeringPressed

    # capa Kommu: navegacion y opcion ALC de la app
    nav_allowed = lateral_active and self.params.get_bool("NavDesiresAllowed")
    nav_suppresses_alc = nav_allowed and navigation_suppresses_alc(carstate, lateral_active)
    lka_disabled = bool(getattr(carstate, "lkaDisabled", False))
    alc_ready = self.is_alc_enabled and not lka_disabled and not nav_suppresses_alc

    # guinio prendido por debajo de la velocidad minima: no arranca hasta soltarlo (bukapilot)
    if one_blinker and self.prev_blinker_dir == LaneChangeDirection.none:
      self.blinker_below_lane_change_speed = below_lane_change_speed
    elif not one_blinker:
      self.blinker_below_lane_change_speed = False

    can_start = (one_blinker and not below_lane_change_speed and not self.blinker_below_lane_change_speed and
                 (now - self.last_alc_cancel) >= ALC_CANCEL_DELAY and not is_road_edge_blinker(md, right_blinker, left_blinker))

    if not lateral_active or not alc_ready or self.lane_change_timer > LANE_CHANGE_TIME_MAX:
      self.lane_change_state = LaneChangeState.off
      self.lane_change_direction = LaneChangeDirection.none
      self.lane_change_timer = 0.0
    else:
      if self.lane_change_state == LaneChangeState.off and can_start and not self.prev_one_blinker:
        self.lane_change_state = LaneChangeState.preLaneChange
        self.lane_change_timer = 0.0
        # Initialize lane change direction to prevent UI alert flicker
        self.lane_change_direction = self.get_lane_change_direction(carstate)

      elif self.lane_change_state == LaneChangeState.preLaneChange:
        # Update lane change direction
        self.lane_change_direction = self.get_lane_change_direction(carstate)

        torque_applied = self.steering_pressed and \
                         ((carstate.steeringTorque > 0 and self.lane_change_direction == LaneChangeDirection.left) or
                          (carstate.steeringTorque < 0 and self.lane_change_direction == LaneChangeDirection.right))

        blindspot_detected = ((carstate.leftBlindspot and self.lane_change_direction == LaneChangeDirection.left) or
                              (carstate.rightBlindspot and self.lane_change_direction == LaneChangeDirection.right))

        if not can_start:
          self.lane_change_state = LaneChangeState.off
          self.lane_change_direction = LaneChangeDirection.none
          self.lane_change_timer = 0.0
        elif torque_applied and not blindspot_detected:
          self.lane_change_state = LaneChangeState.laneChangeStarting
          self.lane_change_timer = 0.0

      elif self.lane_change_state == LaneChangeState.laneChangeStarting:
        self.lane_change_timer += DT_MDL

        # capa Kommu: soltar el guinio o cambiarlo de lado termina el cambio en curso (no vuelve al
        # carril de origen: en el KA2 la direccion tira fuerte, igual que en bukapilot) y frena
        # un cambio nuevo por ALC_CANCEL_DELAY
        if not one_blinker or blinker_dir_changed:
          self.last_alc_cancel = now

        if lane_change_prob < 0.02 and self.lane_change_timer >= LANE_CHANGE_START_TIME:
          self.lane_change_timer = 0.0
          if can_start:
            self.lane_change_state = LaneChangeState.preLaneChange
            self.lane_change_direction = self.get_lane_change_direction(carstate)
          else:
            self.lane_change_state = LaneChangeState.off
            self.lane_change_direction = LaneChangeDirection.none

    self.prev_one_blinker = one_blinker and lateral_active
    self.prev_blinker_dir = blinker_dir

    base_desire = log.Desire.none
    if self.lane_change_state == LaneChangeState.laneChangeStarting:
      if self.lane_change_direction == LaneChangeDirection.left:
        base_desire = log.Desire.laneChangeLeft
      elif self.lane_change_direction == LaneChangeDirection.right:
        base_desire = log.Desire.laneChangeRight
    self.desire = base_desire

    # capa Kommu: con ruta cargada la navegacion pide giro/cambio y gana sobre el ALC
    nav_offered = log.Desire.none
    if nav_allowed:
      nav_offered = navigation_desire(carstate, lateral_active)
      if nav_offered != log.Desire.none:
        self.desire = nav_offered
        if self.lane_change_state != LaneChangeState.off:
          self.lane_change_state = LaneChangeState.off
          self.lane_change_direction = LaneChangeDirection.none
          self.lane_change_timer = 0.0

    # T1 GIRO 19-12: guinio a baja velocidad = aviso de giro al modelo (no pisa un cambio de carril ni la navegacion)
    if self.t1_aviso is not None:
      lado = self.t1_aviso.update(carstate, lateral_active)
      if lado != 0 and self.desire == log.Desire.none and self.lane_change_state != LaneChangeState.laneChangeStarting:
        self.desire = log.Desire.turnLeft if lado > 0 else log.Desire.turnRight

    self._log_final_desire(base_desire, nav_offered, one_blinker, lateral_active)

  def _log_final_desire(self, base_desire, nav_offered, one_blinker, lateral_active):
    final_name, offered_name, base_name = _desire_name(self.desire), _desire_name(nav_offered), _desire_name(base_desire)
    nav_took_over = offered_name != "none" and final_name == offered_name
    if nav_took_over:
      source = "nav"
    elif offered_name != "none":
      source = "nav_blocked_safety"
    elif base_name != "none":
      source = "alc"
    else:
      source = "none"
    key = (final_name, offered_name, base_name, source, int(one_blinker), self.lane_change_state)
    if key != self._last_final_desire_log_key and (final_name != "none" or offered_name != "none"):
      cloudlog.warning(f"desire_final={final_name} source={source} nav_offered={offered_name} base={base_name} "
                       f"alc_state={self.lane_change_state} blinker={int(one_blinker)} lateral={int(lateral_active)}")
    self._last_final_desire_log_key = key
