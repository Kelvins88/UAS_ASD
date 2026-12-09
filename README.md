# UAS 1604D474 - Monitoring Spasial Adaptif di Edge (Jalur A, kelompok kl4)

Purwarupa sistem cerdas terdistribusi: 3 agen sensor + 1 koordinator berkomunikasi via MQTT (Mosquitto),
dijalankan di k3s pada Raspberry Pi (arm64, satu node). Sensor menaikkan laju sampling saat anomali suhu
(otonomi lokal), koordinator memerintahkan laju lebih tinggi, dan semua keputusan terjadi di edge.

- Anggota: `KelvinLetsen-160423109`, `WilsonPirono-160423065`, `Ramadhani Setiawan-160424153`, `Umar Faaruq-160424155`, `Daner Rifaldo Rayhan Wahyudi-160424148`
- Link Laporan & Video : `https://drive.google.com/drive/folders/1BFsLrWfN_ZVDMBd08HEam-iFcVoXBpvX?usp=sharing`
## Struktur repo

| Folder | Isi |
|---|---|
| `app/` | `agent.py` (1 kode, peran lewat `AGENT_ROLE`), `Dockerfile`, `requirements.txt` (terkunci) |
| `k8s/` | Manifest: namespace, Mosquitto (+ConfigMap auth/ACL), ConfigMap agen, Deployment agen, `secret.example.sh` |
| `scripts/` | `uji_gangguan.sh` (broker mati 60 s + pod-kill), `baseline_run.py`, `baseline_analyze.py` |
| `dashboard/` | `dashboard_edge_kl4.html` (dashboard real-time via MQTT WebSocket) |
| `results/` | Log mentah dan CSV hasil uji (tidak diedit) |

Topic MQTT: `edge/kl4/<agen>/telemetry|cmd|status`. Payload JSON berisi `ts` dan `seq`. Heartbeat 2 Hz di
`status` (retained), LWT = `offline`. Auth + ACL per user di `k8s/mosquitto-config.yaml`.

## Versi (reproducibility)

k3s v1.36.4 (arm64) | Python 3.12.7 (image `python:3.12.7-slim`) | paho-mqtt 2.1.0 |
Mosquitto 2.0.18 | image agen `edge-agent:1.5` (bukan `:latest`).
Image dibangun lokal di Pi dan diimpor ke containerd k3s (tanpa registry eksternal).

## Cara menjalankan dari nol (15 langkah)

Prasyarat: Raspberry Pi/VM arm64 atau x86 dengan k3s, `kubectl`, Docker, Python 3.

```bash
# 1. Ambil kode
git clone <URL-REPO> UAS_ASD && cd UAS_ASD

# 2. Namespace
kubectl apply -f k8s/namespace.yaml

# 3. Kredensial MQTT (tidak di-commit). Ganti password dashboard sesuai selera.
export MONITOR_PASS='<password-dashboard>'
bash k8s/secret.example.sh            # jika sudah ada: kubectl delete secret mqtt-creds -n kl4

# 4. Build image agen
docker build -t edge-agent:1.5 app/

# 5. Impor image ke containerd k3s
docker save edge-agent:1.5 | sudo k3s ctr -n k8s.io images import -

# 6. Deploy broker (ConfigMap auth+ACL, Deployment, Service)
kubectl apply -f k8s/mosquitto-config.yaml -f k8s/mosquitto.yaml
kubectl rollout status deploy/mosquitto -n kl4

# 7. Deploy agen (ConfigMap + 3 sensor + koordinator)
kubectl apply -f k8s/agent-config.yaml -f k8s/agents.yaml
kubectl rollout status deploy/coordinator -n kl4

# 8. Cek semua pod Running dan image bukan :latest
kubectl get pods -n kl4 -o wide
kubectl get pods -n kl4 -o jsonpath='{range .items[*]}{.metadata.name}{"  "}{.spec.containers[*].image}{"\n"}{end}'

# 9. Cek telemetri + heartbeat di broker (tanpa memasang klien MQTT di host)
PW=$(kubectl get secret mqtt-creds -n kl4 -o jsonpath='{.data.monitor}' | base64 -d)
kubectl exec -n kl4 deploy/mosquitto -- mosquitto_sub -h localhost -u monitor -P "$PW" -t 'edge/#' -v -C 12 -W 20

# 10. Dashboard: buka dashboard/dashboard_edge_kl4.html di browser.
#     Alamat node = IP Pi (atau localhost), port WebSocket 31901, user monitor, password = $PW dari langkah 9.

# 11. Uji gangguan (broker mati 60 s dan pod dihapus, 3 ulangan, +-10 menit). Hasil -> results/<stempel>/
N=3 TARGET=sensor-2 bash scripts/uji_gangguan.sh

# 12. Siapkan lingkungan evaluasi
python3 -m venv .venv && source .venv/bin/activate
pip install -r scripts/requirements-eval.txt

# 13. Eksperimen baseline: cek koneksi dulu, lalu jalankan (9 run, +-38 menit, progres tampil langsung)
python scripts/baseline_run.py --check
python scripts/baseline_run.py        # hasil -> results/baseline/<stempel>/

# 14. Analisis baseline -> tabel_baseline.csv/.md dan grafik_baseline.png di folder yang sama
python scripts/baseline_analyze.py results/baseline/<stempel>

# 15. (Opsional) bersihkan
kubectl delete namespace kl4
```

link Log Pengguan AI :
https://claude.ai/share/fe25fddb-c9e1-4546-9da6-1633021eaa98
