#!/usr/bin/env bash
# Applies MQTT user and ACL changes to a RUNNING EMQX, without restarting it.
#
# EMQX only reads users.csv and acl.conf when the authentication/authorization
# settings are created, so after
#   ./create-secrets.sh             (new user in default/emqx-mqtt-users)
#   kubectl apply -f acl.yaml       (new rules)
# run this script. It:
#   1. waits until the pod sees the new secret/configmap (kubelet syncs mounted
#      files within ~1 minute);
#   2. creates in EMQX every user of users.csv that doesn't exist yet (existing
#      users and their passwords are left alone), through the REST API with a
#      temporary dashboard admin that is deleted afterwards;
#   3. makes EMQX re-read acl.conf: points the file source to a symlink of the
#      same file and back (each change re-reads it, with no gap without rules).
# The final EMQX config is the same as in emqx.yaml.
#
# EMQX_EXEC overrides how commands are run inside EMQX (default: the
# emqx-core-0 pod); SKIP_WAIT=1 skips step 1.
set -euo pipefail

EMQX_EXEC=${EMQX_EXEC:-"kubectl -n default exec -i emqx-core-0 --"}

if [[ -z ${SKIP_WAIT:-} ]]; then
  want_acl=$(kubectl -n default get configmap emqx-acl -o jsonpath='{.data.acl\.conf}')
  want_users=$(kubectl -n default get secret emqx-mqtt-users -o jsonpath='{.data.users\.csv}' | base64 -d)
  echo "waiting for EMQX to see the current users.csv and acl.conf..."
  for _ in $(seq 60); do
    if [[ $($EMQX_EXEC cat /etc/zeroinfra/acl/acl.conf) == "$want_acl" &&
          $($EMQX_EXEC cat /etc/zeroinfra/auth/users.csv) == "$want_users" ]]; then
      ok=1; break
    fi
    sleep 5
  done
  [[ -n ${ok:-} ]] || { echo "timed out: the pod still has old files" >&2; exit 1; }
fi

$EMQX_EXEC sh -s <<'INNER'
set -eu
API=http://127.0.0.1:18083/api/v5
ADMIN=zi_reload_auth_tmp
PW=$(head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)
emqx ctl admins del "$ADMIN" >/dev/null 2>&1 || true
emqx ctl admins add "$ADMIN" "$PW" "temporary, reload-auth.sh" administrator >/dev/null
trap 'emqx ctl admins del "$ADMIN" >/dev/null 2>&1 || true' EXIT

TOKEN=$(curl -sf -X POST "$API/login" -H 'Content-Type: application/json' \
  -d "{\"username\":\"$ADMIN\",\"password\":\"$PW\"}" | sed 's/.*"token":"\([^"]*\)".*/\1/')

echo "users:"
tail -n +2 /etc/zeroinfra/auth/users.csv | while IFS=, read -r user pass superuser || [ -n "$user" ]; do
  [ -n "$user" ] || continue
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST \
    "$API/authentication/password_based:built_in_database/users" \
    -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    -d "{\"user_id\":\"$user\",\"password\":\"$pass\",\"is_superuser\":${superuser:-false}}")
  case $code in
    201) echo "  $user: created" ;;
    409) echo "  $user: already exists (password not changed)" ;;
    *)   echo "  $user: ERROR (HTTP $code)"; exit 1 ;;
  esac
done

echo "acl:"
ACL=/etc/zeroinfra/acl/acl.conf
ln -sf "$ACL" /tmp/acl-reload.conf
for path in /tmp/acl-reload.conf "$ACL"; do
  printf 'authorization.sources = [{type = file, enable = true, path = "%s"}]\n' "$path" > /tmp/authz-reload.hocon
  emqx ctl conf load --merge /tmp/authz-reload.hocon >/dev/null
done
rm -f /tmp/authz-reload.hocon /tmp/acl-reload.conf
emqx ctl authz cache-clean all >/dev/null
echo "  $ACL reloaded"
INNER
