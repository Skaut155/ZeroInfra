#!/usr/bin/env bash
# Creates the MQTT credentials as Kubernetes Secrets (never stored in git):
#
#   default/emqx-mqtt-users      users.csv imported by EMQX at startup
#   monitoring/mqtt-credentials  username/password used by mqtt2prometheus
#
# Passwords are random. Existing secrets are left untouched, so this is safe
# to run again. Run it BEFORE applying emqx.yaml.
#
# Read a password later with:
#   kubectl -n default get secret emqx-mqtt-users -o jsonpath='{.data.gateway-password}' | base64 -d
set -euo pipefail

gen_password() { head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24; }

if kubectl -n default get secret emqx-mqtt-users >/dev/null 2>&1; then
  echo "default/emqx-mqtt-users already exists, leaving it as is."
else
  gateway_pw=$(gen_password)
  m2p_pw=$(gen_password)
  users_csv=$(printf 'user_id,password,is_superuser\ngateway,%s,false\nmqtt2prometheus,%s,false\n' "$gateway_pw" "$m2p_pw")

  kubectl -n default create secret generic emqx-mqtt-users \
    --from-literal=users.csv="$users_csv" \
    --from-literal=gateway-password="$gateway_pw" \
    --from-literal=mqtt2prometheus-password="$m2p_pw"
fi

if kubectl -n monitoring get secret mqtt-credentials >/dev/null 2>&1; then
  echo "monitoring/mqtt-credentials already exists, leaving it as is."
else
  m2p_pw=$(kubectl -n default get secret emqx-mqtt-users \
    -o jsonpath='{.data.mqtt2prometheus-password}' | base64 -d)
  kubectl -n monitoring create secret generic mqtt-credentials \
    --from-literal=username=mqtt2prometheus \
    --from-literal=password="$m2p_pw"
fi
