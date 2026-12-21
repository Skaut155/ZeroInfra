# ZeroInfra backend

Receives the metrics and SOS alerts that the app publishes over MQTT when the phone has internet, stores them and shows them in Grafana. The LoRa mesh does not depend on it.

```
                    ┌─ …/metrics → mqtt2prometheus ─┐
app ── MQTT ─→ EMQX ┤                               ├→ Prometheus → Grafana
                    └─ …/alerts  → alerts-exporter ─┘
```

## Services

| Service | What it does | Namespace | Port | Documentation |
|---|---|---|---|---|
| EMQX | MQTT broker, the entry point | `default` | NodePort 8085, public at `nattech.fib.upc.edu:40375` | [emqx](yaml-files/emqx/README.md) |
| mqtt2prometheus | Node metrics → Prometheus | `monitoring` | 9641, internal | [mqtt2prometheus](yaml-files/mqtt2prometheus/README.md) |
| alerts-exporter | SOS alerts → Prometheus (our own code) | `monitoring` | 9642, internal | [alerts-exporter](yaml-files/alerts-exporter/README.md) |
| Grafana | Dashboard and map | `monitoring` | NodePort 8086 | [grafana](yaml-files/grafana/README.md) |
| Prometheus | Collects and stores the metrics | `prometheus` | 80, internal | [below](#prometheus) |

## Folders

| Path | Contents |
|---|---|
| `yaml-files/` | Kubernetes manifests, one folder per service |
| `simulator/` | Scripts to test the backend without boards ([below](#testing)) |

The cluster is managed with the YAML files only; Terraform is no longer used.

## MQTT contract

`<node_id>` is the node number as 8 hex digits, without `!` (e.g. `82e09b4e`). Payloads are JSON and are sent with QoS 1.

| Topic | When | Details |
|---|---|---|
| `zeroinfra/nodes/<node_id>/metrics` | Every 5 minutes | [fields](yaml-files/mqtt2prometheus/README.md#message-format) |
| `zeroinfra/nodes/<node_id>/alerts` | As soon as an alert is raised or resolved | [fields](yaml-files/alerts-exporter/README.md#message-format) |

If a field changes, the app (`app/lib/data/backend/`), the service that reads it, the dashboard and the simulator must change together.

## Cluster access

k3s on two Ubuntu 24.04 virtual machines at the FIB:

| Node | Role | IP | SSH |
|---|---|---|---|
| cyborg | server (control plane) | 172.16.4.37 | `ssh -p 40379 alumne@nattech.fib.upc.edu` |
| asterix | agent | 172.16.4.33 | `ssh -p 40339 alumne@nattech.fib.upc.edu` |

The Kubernetes API is not public. Keep a tunnel open while using `kubectl` (the kubeconfig is not in the repository):

```bash
ssh -N -L 6443:127.0.0.1:6443 -p 40379 alumne@nattech.fib.upc.edu
kubectl get nodes
```

More about the machines, access, the firewall and where the credentials are: [`docs/BACKEND.md`](../docs/BACKEND.md).

## Deploying changes

```bash
cd yaml-files
kubectl diff -k .     # what would change
kubectl apply -k .    # mqtt2prometheus, alerts-exporter and Grafana
```

Configuration files become ConfigMaps whose name includes a hash of the content, so editing one restarts only the service that uses it.

EMQX is **not** included in `apply -k`: see [its README](yaml-files/emqx/README.md). Prometheus is a Helm release.

## Installing from scratch

1. Install k3s with `service-node-port-range` set to `8080-8089` (the only ports open to the outside).
2. Install [Prometheus](#prometheus).
3. Create the namespace: `kubectl apply -f yaml-files/namespace.yaml`.
4. Install [EMQX](yaml-files/emqx/README.md#deploying-on-a-new-cluster).
5. Create the [Grafana admin secret](yaml-files/grafana/README.md#admin-user).
6. Run `kubectl apply -k yaml-files`.

## Prometheus

Installed with the community Helm chart and its default values (no values file):

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install prometheus prometheus-community/prometheus --version 29.47.2 \
  --namespace prometheus --create-namespace
```

- It finds our services through the `prometheus.io/scrape`, `port` and `path` annotations of their pods and reads them every minute. A new service only needs those annotations.
- It keeps 15 days of history on an 8 GiB volume.
- To open its UI at http://localhost:9090:
  `kubectl -n prometheus port-forward svc/prometheus-server 9090:80`

## Testing

```bash
cd simulator
pip install -r requirements.txt
python node_simulator.py      # 5 nodes sending metrics and random emergencies
python manual_alert.py        # raise and resolve one alert by hand, as sim-01
```

**Both publish to the production broker by default.** `node_simulator.py` accepts `--host`, `--port`, `--nodes` and `--interval`; the settings of `manual_alert.py` are at the top of the file.

To watch what reaches the broker:

```bash
mosquitto_sub -h nattech.fib.upc.edu -p 40375 -t 'zeroinfra/#' -v
```

An alert takes about 30-60 seconds to appear in Grafana, 90 at most: up to 60 s until Prometheus reads it and up to 30 s until the dashboard refreshes.

## Troubleshooting

| Symptom | Where to look |
|---|---|
| Nothing new in Grafana | `mosquitto_sub` as above. If messages arrive, check `kubectl -n monitoring get pods` and the Prometheus targets (`/targets` in its UI) |
| Metrics arrive but alerts don't, or the other way round | The logs of the service in charge: `kubectl -n monitoring logs deploy/alerts-exporter` or `deploy/mqtt2prometheus` |
| Many pods failing and no DNS after a reboot | The firewall is blocking pod traffic: see [the firewall section](../docs/BACKEND.md#cortafuegos) |
| `kubectl`: connection refused on 127.0.0.1:6443 | The SSH tunnel is closed |

## Known limitations

- MQTT authentication is disabled and the connection is not encrypted: anyone who knows the address can publish. See [how to enable it](yaml-files/emqx/README.md#enabling-authentication).
- Nobody is notified of an alert: someone has to be looking at the dashboard.
