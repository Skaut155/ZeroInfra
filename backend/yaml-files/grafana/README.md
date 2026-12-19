# Grafana

Shows the state of the mesh: general indicators, a map with the nodes (green) and active alerts (red), the alerts of the last 24 hours, the last report of each node and how everything evolves over time.

| File | What it is |
|---|---|
| `dashboards/zeroinfra-nodes.json` | The dashboard, also used as home page |
| `provisioning/datasources.yaml` | Connection to Prometheus |
| `provisioning/dashboards.yaml` | Tells Grafana to load the dashboards from files |
| `deployment.yaml` | Volume (2 GiB) and pod |
| `service.yaml` | NodePort 8086 |

## Opening it

From the FIB network, on port 8086 of either node (http://172.16.4.37:8086). From anywhere, with the [cluster tunnel](../../README.md#cluster-access) open:

```bash
kubectl -n monitoring port-forward svc/grafana 3000:80    # http://localhost:3000
```

## Admin user

The credentials are in the secret `monitoring/grafana-admin`, not in git. Create it before the first deployment:

```bash
kubectl -n monitoring create secret generic grafana-admin \
  --from-literal=admin-user=admin --from-literal=admin-password='<password>'
```

Grafana only reads it the first time it starts. To change the password later, do it in Grafana (Profile → Change password) and update the secret so both match. If you are locked out:

```bash
kubectl -n monitoring exec deploy/grafana -- grafana cli admin reset-admin-password '<password>'
```

## Changing the dashboard

Changes can't be saved from the web interface, because the file in git is the only source:

1. Edit the dashboard in Grafana and try the change.
2. Export it as JSON and replace `dashboards/zeroinfra-nodes.json`. Keep the same `uid`.
3. Run `kubectl apply -k ..` from this folder; Grafana restarts with the new version.

To add another dashboard, put its JSON in `dashboards/` and list it under `grafana-dashboards` in [`../kustomization.yaml`](../kustomization.yaml).

## Good to know

- Nodes report every 5 minutes, so most queries use `last_over_time(...[10m])` to avoid gaps. A node that stops reporting disappears after 25 minutes at most.
- The dashboard refreshes every 30 s and Prometheus reads the data every minute.
- The memory limit is 1.5 GiB: with 512 MiB, Grafana 13 was killed for running out of memory.
