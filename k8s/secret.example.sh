#!/usr/bin/env bash
# Buat kredensial MQTT (tidak di-commit). Tiap key = 1 user mosquitto.
kubectl create secret generic mqtt-creds -n kl4 \
  --from-literal=coordinator="$(openssl rand -hex 12)" \
  --from-literal=sensor-1="$(openssl rand -hex 12)" \
  --from-literal=sensor-2="$(openssl rand -hex 12)" \
  --from-literal=sensor-3="$(openssl rand -hex 12)" \
  --from-literal=monitor="${MONITOR_PASS:?set MONITOR_PASS dulu}"
# password dashboard: kubectl get secret mqtt-creds -n kl4 -o jsonpath='{.data.monitor}' | base64 -d
