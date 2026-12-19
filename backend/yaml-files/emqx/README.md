# EMQX (MQTT broker)

| File | What it is |
|---|---|
| `emqx.yaml` | The `EMQX` resource (managed by the emqx-operator): image, authentication, authorization and mounted files |
| `acl.yaml` | ConfigMap `emqx-acl`: which user may publish/subscribe to which topics |
| `create-secrets.sh` | Creates the MQTT users' passwords as Secrets (never in git); adds missing users, never changes existing passwords |
| `reload-auth.sh` | Applies new users / ACL rules to the running EMQX without restarting it |
| `outside-service.yaml` | NodePort 8085 exposing MQTT outside the cluster (public: `nattech.fib.upc.edu:40375`) |

## Authentication

> **Currently DISABLED** (`enable: false` in `emqx.yaml`): any client can
> connect without credentials and publish/subscribe to any topic. Clients that
> still send a username/password are accepted too. The users, ACL and scripts
> below are kept so it can be turned back on live: in `emqx.yaml` set both
> `enable: true` and `no_match: deny`, `kubectl apply -f emqx.yaml`, then
> `./reload-auth.sh`.

When enabled, clients must log in with a username and password. Anonymous
clients and wrong passwords are refused.

| User | Allowed | Used by |
|---|---|---|
| `gateway` | **publish** `zeroinfra/nodes/+/metrics` and `zeroinfra/nodes/+/alerts` | Mesh gateways (the app), `simulator/node_simulator.py` |
| `mqtt2prometheus` | **subscribe** `zeroinfra/nodes/+/metrics` | mqtt2prometheus (secret `monitoring/mqtt-credentials`) |
| `alerts-exporter` | **subscribe** `zeroinfra/nodes/+/alerts` | alerts-exporter (secret `monitoring/alerts-exporter-mqtt`) |

Anything else is denied. Denied publishes are dropped silently; denied
subscriptions get a "denied" SUBACK.

Get the gateway password:

```bash
kubectl get secret emqx-mqtt-users -o jsonpath='{.data.gateway-password}' | base64 -d; echo
```

Run the simulator with it:

```bash
python node_simulator.py --username gateway --password '<password>'
```

## Deploying on a new cluster

```bash
./create-secrets.sh          # 1. passwords (also creates monitoring/mqtt-credentials)
kubectl apply -f acl.yaml    # 2. ACL
kubectl apply -f emqx.yaml   # 3. broker
kubectl apply -f outside-service.yaml
```

The secrets and the ACL must exist before `emqx.yaml`: EMQX reads both files
when the authentication/authorization settings are applied.

### Enabling auth on an EMQX that already runs without it

The operator pushes the new settings to the *running* pod before it adds the
new volumes, so EMQX rejects them (`failed_to_read_acl_file`, condition
`ConfigApplied=False`). Apply in two steps:

1. `emqx.yaml` without the `authentication` and `authorization` blocks (only the
   `coreTemplate` volumes). The pod restarts with the files mounted.
2. The full `emqx.yaml`. Settings are applied live, without a restart.

## Users and passwords

The `users.csv` in secret `emqx-mqtt-users` is imported when EMQX starts, but
it only **adds users that don't exist yet**. Changing a password in the secret
does not change it in EMQX. To change a password:

1. EMQX dashboard → Access Control → Authentication → Users → edit the user.
2. Update the secret too, so it stays the source of truth (and, for
   mqtt2prometheus, `monitoring/mqtt-credentials`, then restart it).

To add a user:

1. Add it to `USERS` in `create-secrets.sh` and run it (adds the user's
   password to the secrets; existing passwords are kept).
2. Add its rules to `acl.yaml` and `kubectl apply -f acl.yaml`.
3. `./reload-auth.sh`: waits until the pod sees the new files (up to ~1 min),
   creates the missing users in EMQX and re-reads the ACL. No restart, clients
   stay connected.

Only ACL changes? Steps 2 and 3. (Restarting the pod, `kubectl delete pod
emqx-core-0`, also works but cuts every client off for ~20 s.)
