#!/usr/bin/env bash
# Creates the MQTT credentials as Kubernetes Secrets (never stored in git):
#
#   default/emqx-mqtt-users             users.csv imported by EMQX at startup,
#                                       plus <user>-password for every user
#   monitoring/mqtt-credentials         username/password for mqtt2prometheus
#   monitoring/alerts-exporter-mqtt     username/password for alerts-exporter
#
# Passwords are random. Existing passwords are never changed: running it again
# only adds the users that are missing, so it is safe to re-run (e.g. after a
# user is added to USERS below). Run it BEFORE applying emqx.yaml.
#
# NOTE: EMQX only imports users.csv at startup. A user added while EMQX is
# already running must also be created in EMQX (see README.md).
#
# Read a password later with:
#   kubectl -n default get secret emqx-mqtt-users -o jsonpath='{.data.gateway-password}' | base64 -d
set -euo pipefail

USERS=(gateway mqtt2prometheus alerts-exporter)

gen_password() { head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24; }

get_key() {  # namespace secret key -> decoded value, empty if missing
  kubectl -n "$1" get secret "$2" -o jsonpath="{.data.$3}" 2>/dev/null | base64 -d
}

# --- default/emqx-mqtt-users ------------------------------------------------
# Never treat "can't reach the cluster" as "no secret": that would replace
# every existing password.
if err=$(kubectl -n default get secret emqx-mqtt-users -o name 2>&1); then
  exists=true
elif [[ $err == *NotFound* ]]; then
  exists=false
else
  echo "cannot read default/emqx-mqtt-users: $err" >&2
  exit 1
fi

declare -A pw
changed=false
for user in "${USERS[@]}"; do
  pw[$user]=""
  if $exists; then
    pw[$user]=$(get_key default emqx-mqtt-users "$user-password")
  fi
  if [[ -z ${pw[$user]} ]]; then
    pw[$user]=$(gen_password)
    echo "new password for MQTT user '$user'"
    changed=true
  fi
done

if $changed; then
  users_csv='user_id,password,is_superuser'
  args=()
  for user in "${USERS[@]}"; do
    users_csv+=$'\n'"$user,${pw[$user]},false"
    args+=(--from-literal="$user-password=${pw[$user]}")
  done
  kubectl -n default create secret generic emqx-mqtt-users \
    --from-literal=users.csv="$users_csv" "${args[@]}" \
    --dry-run=client -o yaml | kubectl apply -f -
else
  echo "default/emqx-mqtt-users already has every user, leaving it as is."
fi

# --- per-service secrets ----------------------------------------------------
service_secret() {  # namespace secret user
  if [[ $(get_key "$1" "$2" password) == "${pw[$3]}" ]]; then
    echo "$1/$2 is up to date."
    return
  fi
  kubectl -n "$1" create secret generic "$2" \
    --from-literal=username="$3" --from-literal=password="${pw[$3]}" \
    --dry-run=client -o yaml | kubectl apply -f -
}

service_secret monitoring mqtt-credentials mqtt2prometheus
service_secret monitoring alerts-exporter-mqtt alerts-exporter
