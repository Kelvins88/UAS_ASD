#!/usr/bin/env bash
# n ulangan: (A) broker mati 60 s, (B) hapus pod sensor. Hasil -> results/<stamp>/
set -u
NS=kl4; N=${N:-3}; TARGET=${TARGET:-sensor-2}
OUT=results/$(date +%Y%m%d_%H%M%S); mkdir -p "$OUT"; T0=$(date -Iseconds)
echo "run,skenario,mulai_iso,pulih_k8s_s" > "$OUT/uji.csv"
now(){ date +%s.%N; }
calc(){ awk "BEGIN{printf \"%.2f\", $1}"; }
ready_new(){ kubectl get pod -n $NS -l app=$1 -o jsonpath='{range .items[*]}{.metadata.name} {.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}' | grep -v "^$2 " | grep -q " True$"; }
for i in $(seq 1 "$N"); do
  echo "== run $i: broker mati 60 s"; iso=$(date -Iseconds)
  kubectl scale deploy/mosquitto -n $NS --replicas=0 >/dev/null; sleep 60
  s=$(now); kubectl scale deploy/mosquitto -n $NS --replicas=1 >/dev/null
  kubectl rollout status deploy/mosquitto -n $NS --timeout=120s >/dev/null
  echo "$i,broker_60s,$iso,$(calc "$(now)-$s")" >> "$OUT/uji.csv"; sleep 45
  echo "== run $i: hapus pod $TARGET"
  old=$(kubectl get pod -n $NS -l app=$TARGET -o jsonpath='{.items[0].metadata.name}')
  iso=$(date -Iseconds); s=$(now)
  kubectl delete pod -n $NS "$old" --wait=false >/dev/null
  until ready_new "$TARGET" "$old"; do sleep 0.2; done
  echo "$i,pod_kill_$TARGET,$iso,$(calc "$(now)-$s")" >> "$OUT/uji.csv"; sleep 45
done
for d in coordinator sensor-1 sensor-2 sensor-3; do kubectl logs -n $NS deploy/$d --since-time="$T0" > "$OUT/$d.jsonl" 2>/dev/null; done
kubectl get pods -n $NS -o wide > "$OUT/pods_akhir.txt"
echo "Selesai -> $OUT"; cat "$OUT/uji.csv"
