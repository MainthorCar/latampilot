// capa 1 (KA2): mide el modelo 1.0 partido (vision + politica) con el corredor C++,
// incluyendo la conversion de entradas y la lectura de salidas, como lo haria modeld.
// Uso: medir_npu vision.rknn politica.rknn [cuadros] [mascara_vision] [mascara_politica]
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <thread>
#include <vector>

#include "rknn_runner.h"

static double ms_now() {
  return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

int main(int argc, char **argv) {
  if (argc < 3) { fprintf(stderr, "uso: %s vision.rknn politica.rknn [cuadros] [mv] [mp]\n", argv[0]); return 1; }
  const int cuadros = argc > 3 ? atoi(argv[3]) : 200;
  const int mv = argc > 4 ? atoi(argv[4]) : 7, mp = argc > 5 ? atoi(argv[5]) : 7;
  void *v = rkr_open(argv[1], mv), *p = rkr_open(argv[2], mp);
  if (!v || !p) return 2;
  printf("driver NPU: %s\n", rkr_driver_version(v));

  std::mt19937 rng(1);
  std::vector<std::vector<uint8_t>> vin(rkr_num_inputs(v));
  for (int i = 0; i < rkr_num_inputs(v); i++) {
    vin[i].resize(rkr_input_elems(v, i));
    for (auto &x : vin[i]) x = rng() & 0xff;
    printf("vision entrada %d %s %d fmt=%d\n", i, rkr_input_name(v, i), rkr_input_elems(v, i), rkr_input_fmt(v, i));
  }
  std::vector<std::vector<float>> vout(rkr_num_outputs(v));
  for (int i = 0; i < rkr_num_outputs(v); i++) { vout[i].resize(rkr_output_elems(v, i)); rkr_bind_output(v, i, vout[i].data()); }

  int idx_mean = -1;
  std::vector<std::vector<float>> pin(rkr_num_inputs(p));
  for (int i = 0; i < rkr_num_inputs(p); i++) {
    pin[i].assign(rkr_input_elems(p, i), 0.f);
    if (std::string(rkr_input_name(p, i)).find("mean") != std::string::npos) idx_mean = i;
    printf("politica entrada %d %s %d fmt=%d\n", i, rkr_input_name(p, i), rkr_input_elems(p, i), rkr_input_fmt(p, i));
  }
  {
    std::normal_distribution<float> nd(0.f, 0.5f);
    for (int i = 0; i < rkr_num_inputs(p); i++) if (i != idx_mean) for (auto &x : pin[i]) x = nd(rng);
  }
  std::vector<std::vector<float>> pout(rkr_num_outputs(p));
  for (int i = 0; i < rkr_num_outputs(p); i++) { pout[i].resize(rkr_output_elems(p, i)); rkr_bind_output(p, i, pout[i].data()); }
  if (idx_mean < 0) { fprintf(stderr, "no encuentro la entrada mean_1 de la politica\n"); return 3; }

  // Modo muestras reales: RKR_MUESTRAS=carpeta con subcarpetas (vin0.u8, vin1.u8, pin_<nombre>.f32);
  // corre cada una y deja pout_outputs.f32 al lado, para comparar con el modelo original en la PC.
  if (const char *md = getenv("RKR_MUESTRAS")) {
    auto rd = [](const std::string &f, void *d, size_t b) { FILE *fp = fopen(f.c_str(), "rb"); if (!fp) return false; size_t n = fread(d, 1, b, fp); fclose(fp); return n == b; };
    int hechas = 0;
    for (int k = 0; k < 1000; k++) {
      const std::string dir = std::string(md) + "/" + std::to_string(k);
      if (!rd(dir + "/vin0.u8", vin[0].data(), vin[0].size())) break;
      rd(dir + "/vin1.u8", vin[1].data(), vin[1].size());
      for (int i = 0; i < rkr_num_inputs(p); i++)
        if (i != idx_mean) rd(dir + "/pin_" + rkr_input_name(p, i) + ".f32", pin[i].data(), pin[i].size() * 4);
      for (int i = 0; i < rkr_num_inputs(v); i++) rkr_set_u8(v, i, vin[i].data());
      if (rkr_run(v) != 0) return 4;
      std::copy(vout[0].begin(), vout[0].end(), pin[idx_mean].begin());
      for (int i = 0; i < rkr_num_inputs(p); i++) rkr_set_f32(p, i, pin[i].data());
      if (rkr_run(p) != 0) return 5;
      FILE *fo = fopen((dir + "/pout_outputs.f32").c_str(), "wb");
      for (int i = 0; i < rkr_num_outputs(p); i++)
        if (std::string(rkr_output_name(p, i)) == "outputs") fwrite(pout[i].data(), 4, pout[i].size(), fo);
      fclose(fo);
      hechas++;
    }
    printf("muestras corridas: %d\n", hechas);
    rkr_close(v); rkr_close(p);
    return 0;
  }

  std::vector<double> fv, sv, rv, gv;
  std::vector<double> total, tv, tp, npu_v, npu_p;
  for (int k = 0; k < cuadros + 10; k++) {
    vin[0][k % vin[0].size()] ^= 1;  // que cambie algo cada cuadro
    const double t0 = ms_now();
    if (getenv("RKR_HILOS")) {
      std::thread th([&] { rkr_set_u8(v, 1, vin[1].data()); });
      rkr_set_u8(v, 0, vin[0].data());
      th.join();
    } else {
      for (int i = 0; i < rkr_num_inputs(v); i++) rkr_set_u8(v, i, vin[i].data());
    }
    const double tf = ms_now();
    if (rkr_run(v) != 0) { fprintf(stderr, "fallo vision\n"); return 4; }
    const double t1 = ms_now();
    double a, b, c; rkr_last_times(v, &a, &b, &c);
    if (k >= 10) { fv.push_back(tf - t0); sv.push_back(a); rv.push_back(b); gv.push_back(c); }
    std::copy(vout[0].begin(), vout[0].end(), pin[idx_mean].begin());
    for (int i = 0; i < rkr_num_inputs(p); i++) rkr_set_f32(p, i, pin[i].data());
    if (rkr_run(p) != 0) { fprintf(stderr, "fallo politica\n"); return 5; }
    const double t2 = ms_now();
    if (k >= 10) {
      total.push_back(t2 - t0); tv.push_back(t1 - t0); tp.push_back(t2 - t1);
      npu_v.push_back(rkr_last_run_us(v) / 1000.0); npu_p.push_back(rkr_last_run_us(p) / 1000.0);
    }
  }
  auto q = [](std::vector<double> x, double f) { std::sort(x.begin(), x.end()); return x[(size_t)(f * (x.size() - 1))]; };
  printf("cuadros=%d mascaras vision=%d politica=%d\n", cuadros, mv, mp);
  printf("TOTAL  mediana %.1f ms  p95 %.1f ms  peor %.1f ms\n", q(total, .5), q(total, .95), q(total, 1));
  printf("vision mediana %.1f ms (NPU puro %.1f) | politica mediana %.1f ms (NPU puro %.1f)\n",
         q(tv, .5), q(npu_v, .5), q(tp, .5), q(npu_p, .5));
  printf("vision desglose: convertir %.1f | inputs_set %.1f | run %.1f | outputs_get %.1f ms\n", q(fv, .5), q(sv, .5), q(rv, .5), q(gv, .5));
  if (const char *dir = getenv("RKR_VOLCAR")) {  // para comparar con ONNX en la PC
    auto dump = [&](const std::string &n, const void *d, size_t b) { FILE *f = fopen((std::string(dir) + "/" + n).c_str(), "wb"); fwrite(d, 1, b, f); fclose(f); };
    for (int i = 0; i < rkr_num_inputs(v); i++) dump("vin" + std::to_string(i) + ".u8", vin[i].data(), vin[i].size());
    dump("vout0.f32", vout[0].data(), vout[0].size() * 4);
    for (int i = 0; i < rkr_num_inputs(p); i++) dump(std::string("pin_") + rkr_input_name(p, i) + ".f32", pin[i].data(), pin[i].size() * 4);
    for (int i = 0; i < rkr_num_outputs(p); i++) dump(std::string("pout_") + rkr_output_name(p, i) + ".f32", pout[i].data(), pout[i].size() * 4);
  }
  rkr_close(v); rkr_close(p);
  return 0;
}
