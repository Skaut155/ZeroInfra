# EMQX (MQTT broker)

Entry point of the backend: the app publishes here, and [mqtt2prometheus](../mqtt2prometheus/README.md) and [alerts-exporter](../alerts-exporter/README.md) read from it. EMQX 6.3.3, managed by the emqx-operator in namespace `default`. The topics are described in the [backend README](../../README.md#mqtt-contract).

| Address | For |
|---|---|
| `nattech.fib.upc.edu:40375` | Clients on the internet (NodePort 8085) |
| `emqx-listeners.default.svc.cluster.local:1883` | Services inside the cluster |

| File | What it is |
|---|---|
| `emqx.yaml` | The `EMQX` resource (managed by the emqx-operator): image, authentication, authorization and mounted files |
| `acl.yaml` | ConfigMap `emqx-acl`: which user may publish/subscribe to which topics |
| `create-secrets.sh` | Creates the MQTT users' passwords as Secrets (never in git); adds missing users, never changes existing passwords |
| `reload-auth.sh` | Applies new users / ACL rules to the running EMQX without restarting it |
| `outside-service.yaml` | NodePort 8085 exposing MQTT outside the cluster (public: `nattech.fib.upc.edu:40375`) |

## Authentication

> **Currently DISABLED** (`enable: false` in `emqx.yaml`): any client can
> connect without credentials and publish or subscribe to any topic. Clients
> that still send a username and password are accepted too. The users, ACL and
> scripts are kept so it can be [turned back on](#enabling-authentication).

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
# 1. Operator (the cluster runs version 3.0.0)
kubectl apply --server-side=true \
  -f https://github.com/emqx/emqx-operator/releases/latest/download/install.yaml

# 2. Namespace used by some of the secrets, passwords and ACL
kubectl apply -f ../namespace.yaml
./create-secrets.sh
kubectl apply -f acl.yaml

# 3. Broker and public port
kubectl apply -f emqx.yaml
kubectl apply -f outside-service.yaml
```

The secrets and the ACL must exist before `emqx.yaml`, because the pod mounts both.

## Changing the configuration

Edit `emqx.yaml` and run `kubectl apply -f emqx.yaml`. Settings under `config` are applied live; changes to `image` or `coreTemplate` restart the pod and disconnect every client for about 20 seconds.

**Deleting a setting from the file does not remove it from EMQX**, because the new configuration is merged with the running one. Set it explicitly to the value you want, such as `enable: false`.

Check that it was accepted (`ConfigApplied` must be `True`):

```bash
kubectl get emqx emqx -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.message}{"\n"}{end}'
```

## Enabling authentication

1. Run `./create-secrets.sh` to create the missing users. `alerts-exporter` was added after the production secrets were created, so it doesn't have a password there yet.
2. `kubectl apply -f acl.yaml`
3. In `emqx.yaml`, set both `enable` to `true` and `no_match` to `deny`, then `kubectl apply -f emqx.yaml`.
4. `./reload-auth.sh`
5. Restart the services so they read their passwords:
   `kubectl -n monitoring rollout restart deploy/mqtt2prometheus deploy/alerts-exporter`
6. Build the app with `--dart-define=MQTT_USER=gateway --dart-define=MQTT_PASSWORD=<password>`.

Phones without the password stop reporting from step 3 on. Don't run `reload-auth.sh` while authentication is disabled: it turns the ACL on.

If the pod doesn't have the secret and the ACL mounted (the `coreTemplate` volumes), apply those first on their own; otherwise EMQX rejects the settings with `failed_to_read_acl_file`.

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

## Dashboard

```bash
kubectl port-forward svc/emqx-dashboard 18083    # http://localhost:18083
kubectl exec -it emqx-core-0 -- emqx ctl admins passwd admin '<new password>'
```

## Checking it

```bash
mosquitto_sub -h nattech.fib.upc.edu -p 40375 -t 'zeroinfra/#' -v    # what the nodes send
kubectl exec emqx-core-0 -- emqx ctl clients list                     # who is connected
kubectl logs emqx-core-0
```
