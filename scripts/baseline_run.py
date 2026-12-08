#!/usr/bin/env python3
"""Eksperimen baseline Jalur A (kl4): adaptive vs static_low vs local_only.

Tanpa ubah agent.py / tanpa build image. Mode dibuat lewat konfigurasi:
  adaptive   : ANOMALY_TEMP_C=35, koordinator hidup  (sistem Anda sekarang)
  static_low : ANOMALY_TEMP_C=99, koordinator hidup  (tidak pernah boost -> tetap 0,5 Hz)
  local_only : ANOMALY_TEMP_C=35, koordinator mati   (sensor boost sendiri saja)

Tiap run: set mode -> restart pod -> rekam telemetri DUR detik (progres tampil tiap detik).
Urutan diselang-seling (adaptive, static_low, local_only, ulangi) supaya tidak bias waktu.
Konfigurasi dikembalikan ke adaptive saat selesai atau saat Ctrl+C.

Pakai:  python baseline_run.py                 # 3 mode x 3 run x 210 s (+restart) ~ 40 menit
        python baseline_run.py --check         # hanya cek koneksi 15 detik (jalankan DULU)
        python baseline_run.py --runs 1 --dur 60   # uji cepat
"""
import argparse, base64, datetime, json, os, shutil, subprocess, sys, threading, time

import paho.mqtt.client as mqtt

NS = "kl4"
GROUP = "kl4"
SENSORS = ["sensor-1", "sensor-2", "sensor-3"]
HOT_C = 32.0          # batas "anomali nyata" untuk hitung episode (normal ~27, anomali ~37)
MODES = {
    "adaptive":   {"ANOMALY_TEMP_C": "35", "coordinator": 1},
    "static_low": {"ANOMALY_TEMP_C": "99", "coordinator": 1},
    "local_only": {"ANOMALY_TEMP_C": "35", "coordinator": 0},
}


def sh(*args, check=True):
    r = subprocess.run(list(args), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"gagal: {' '.join(args)}\n{r.stderr.strip()}")
    return r.stdout.strip()


def say(msg):
    print(f"\n{msg}", flush=True)


def fmt_t(s):
    s = int(max(0, s))
    return f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- kubernetes
def apply_mode(mode):
    cfg = MODES[mode]
    sh("kubectl", "patch", "configmap", "agent-config", "-n", NS, "--type", "merge",
       "-p", json.dumps({"data": {"ANOMALY_TEMP_C": cfg["ANOMALY_TEMP_C"]}}))
    got = sh("kubectl", "get", "configmap", "agent-config", "-n", NS,
             "-o", "jsonpath={.data.ANOMALY_TEMP_C}")
    if got != cfg["ANOMALY_TEMP_C"]:
        raise RuntimeError(f"ConfigMap tidak berubah (dapat {got!r})")
    sh("kubectl", "scale", "deploy/coordinator", "-n", NS, f"--replicas={cfg['coordinator']}")
    targets = [f"deploy/{s}" for s in SENSORS] + (["deploy/coordinator"] if cfg["coordinator"] else [])
    sh("kubectl", "rollout", "restart", *targets, "-n", NS)
    for t in targets:
        sh("kubectl", "rollout", "status", t, "-n", NS, "--timeout=180s")


def mqtt_password():
    b64 = sh("kubectl", "get", "secret", "mqtt-creds", "-n", NS, "-o", "jsonpath={.data.monitor}")
    return base64.b64decode(b64).decode()


# ---------------------------------------------------------------- collector
class Collector:
    def __init__(self, host, port, tcp, user, pw):
        self.lock = threading.Lock()
        self.fh = None
        self.reset_stats()
        kw = {} if tcp else {"transport": "websockets"}
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                             client_id=f"baseline-{os.getpid()}", **kw)
        self.c.username_pw_set(user, pw)
        self.c.reconnect_delay_set(1, 3)
        self.c.on_connect = self._on_connect
        self.c.on_message = self._on_message
        self.connected = threading.Event()
        self.c.connect_async(host, port, keepalive=10)
        self.c.loop_start()

    def reset_stats(self):
        self.n = 0
        self.per = {s: {"n": 0, "temp": None, "rate": None, "hot": False, "ep": 0} for s in SENSORS}

    def _on_connect(self, c, _u, _f, rc, _p=None):
        if rc == 0:
            c.subscribe(f"edge/{GROUP}/+/telemetry", qos=0)
            self.connected.set()

    def _on_message(self, _c, _u, msg):
        try:
            d = json.loads(msg.payload)
        except ValueError:
            return
        a = msg.topic.split("/")[2]
        if "temp_c" not in d or a not in self.per:
            return
        with self.lock:
            p = self.per[a]
            p["n"] += 1
            self.n += 1
            p["temp"], p["rate"] = d["temp_c"], d.get("rate_hz")
            hot = d["temp_c"] > HOT_C
            if hot and not p["hot"]:
                p["ep"] += 1
            p["hot"] = hot
            if self.fh:
                self.fh.write(json.dumps({"rx": round(time.time(), 3), **d}) + "\n")

    def open(self, path):
        with self.lock:
            self.reset_stats()
            self.fh = open(path, "w", encoding="utf-8")

    def close(self):
        with self.lock:
            if self.fh:
                self.fh.close()
                self.fh = None

    def flush(self):
        with self.lock:
            if self.fh:
                self.fh.flush()

    def stop(self):
        self.close()
        self.c.loop_stop()
        self.c.disconnect()


def line(txt):
    w = shutil.get_terminal_size((110, 20)).columns - 1
    sys.stdout.write("\r" + txt[:w].ljust(w))
    sys.stdout.flush()


def preflight(col, wait=20):
    say(f"[cek] menunggu telemetri dari {len(SENSORS)} sensor (maks {wait} detik)...")
    col.open(os.devnull)
    t0 = time.time()
    while time.time() - t0 < wait:
        with col.lock:
            ok = all(col.per[s]["n"] > 0 for s in SENSORS)
            got = {s: col.per[s]["n"] for s in SENSORS}
        line(f"  terhubung={col.connected.is_set()}  pesan per sensor: {got}")
        if ok:
            print("\n[cek] OK: ketiga sensor mengirim telemetri. Aman dimulai.")
            col.close()
            return True
        time.sleep(1)
    col.close()
    print("\n[cek] GAGAL: tidak semua sensor terdengar. Periksa host/port (--host/--port), "
          "pod Running, dan password user 'monitor'.")
    return False


def run_once(col, mode, k, nruns, idx, total, dur, outdir):
    tag = f"{mode}_run{k}"
    say(f"=== [{idx}/{total}] {mode}  ulangan {k}/{nruns} ===")
    print(f"  mengatur konfigurasi + restart pod ({MODES[mode]}) ...", flush=True)
    t_cfg = time.time()
    apply_mode(mode)
    print(f"  pod siap ({time.time() - t_cfg:.0f} detik). Merekam {dur} detik:", flush=True)
    path = os.path.join(outdir, f"{tag}.jsonl")
    start_iso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    col.open(path)
    t0 = time.time()
    while True:
        el = time.time() - t0
        if el >= dur:
            break
        with col.lock:
            parts = [f"{s[-1]}:{col.per[s]['rate'] or 0:.1f}Hz {col.per[s]['temp'] or 0:.0f}C "
                     f"ep{col.per[s]['ep']}" for s in SENSORS]
            n = col.n
        line(f"  {fmt_t(el)}/{fmt_t(dur)} | pesan {n} | s " + " | s".join(parts))
        col.flush()
        time.sleep(1)
    col.close()
    with col.lock:
        per = {s: dict(v) for s, v in col.per.items()}
        n = col.n
    end_iso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    eps = [per[s]["ep"] for s in SENSORS]
    ok = all(per[s]["n"] > 0 for s in SENSORS) and min(eps) >= 3
    print(f"\n  selesai: {n} pesan, episode anomali per sensor {eps} -> "
          f"{'VALID' if ok else 'PERINGATAN: data kurang (episode <3 atau sensor diam), ulangi run ini'}",
          flush=True)
    return {"tag": tag, "mode": mode, "run": k, "start": start_iso, "end": end_iso,
            "dur_s": dur, "msgs": n, "episodes_per_sensor": eps, "valid": ok,
            "config": MODES[mode], "file": os.path.basename(path)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=None, help="default 31901 (websocket) atau 31883 (--tcp)")
    ap.add_argument("--tcp", action="store_true", help="pakai MQTT TCP NodePort 31883, bukan websocket")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--dur", type=int, default=210, help="detik rekam per run (>=200 agar 3 episode)")
    ap.add_argument("--modes", default="adaptive,static_low,local_only")
    ap.add_argument("--check", action="store_true", help="hanya tes koneksi lalu keluar")
    a = ap.parse_args()
    port = a.port or (31883 if a.tcp else 31901)
    modes = [m.strip() for m in a.modes.split(",")]
    for m in modes:
        if m not in MODES:
            sys.exit(f"mode tidak dikenal: {m}")

    pw = mqtt_password()
    col = Collector(a.host, port, a.tcp, "monitor", pw)
    if not col.connected.wait(10):
        print(f"[cek] tidak bisa terhubung ke {a.host}:{port} "
              f"({'tcp' if a.tcp else 'websocket'}). Coba --tcp atau --port lain.")
        col.stop()
        sys.exit(1)
    if not preflight(col):
        col.stop()
        sys.exit(1)
    if a.check:
        col.stop()
        return

    outdir = os.path.join("results", "baseline", datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(outdir, exist_ok=True)
    total = a.runs * len(modes)
    est = total * (a.dur + 45)
    say(f"Mulai: {total} run x {a.dur} detik (+~45 detik restart). Perkiraan total {fmt_t(est)} menit.\n"
        f"Hasil -> {outdir}\nTekan Ctrl+C kapan saja: konfigurasi otomatis dikembalikan ke adaptive.")
    meta, idx, t_start = [], 0, time.time()
    try:
        for k in range(1, a.runs + 1):
            for m in modes:
                idx += 1
                meta.append(run_once(col, m, k, a.runs, idx, total, a.dur, outdir))
                with open(os.path.join(outdir, "meta.json"), "w", encoding="utf-8") as f:
                    json.dump(meta, f, indent=1)
                left = (total - idx) * (a.dur + 45)
                print(f"  progres total: {idx}/{total} run | berlalu {fmt_t(time.time() - t_start)} "
                      f"| sisa ~{fmt_t(left)}", flush=True)
    except KeyboardInterrupt:
        say("Dihentikan pengguna.")
    finally:
        say("Mengembalikan konfigurasi ke adaptive ...")
        try:
            apply_mode("adaptive")
            print("  konfigurasi dikembalikan (ANOMALY_TEMP_C=35, koordinator=1).")
        except Exception as e:  # noqa
            print(f"  GAGAL mengembalikan otomatis: {e}\n  Lakukan manual: kubectl patch configmap agent-config "
                  f"-n {NS} --type merge -p '{{\"data\":{{\"ANOMALY_TEMP_C\":\"35\"}}}}' ; "
                  f"kubectl scale deploy/coordinator -n {NS} --replicas=1 ; kubectl rollout restart "
                  f"deploy/sensor-1 deploy/sensor-2 deploy/sensor-3 deploy/coordinator -n {NS}")
        col.stop()
    bad = [m["tag"] for m in meta if not m["valid"]]
    print(f"\nSelesai. Run valid: {len(meta) - len(bad)}/{len(meta)}" + (f" | ulangi: {bad}" if bad else ""))
    print(f"Berikutnya: python baseline_analyze.py {outdir}")


if __name__ == "__main__":
    main()
