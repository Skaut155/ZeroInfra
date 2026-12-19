# mqtt2prometheus

Turns the periodic report of each node into Prometheus metrics. It is the public image [`hikhvar/mqtt2prometheus`](https://github.com/hikhvar/mqtt2prometheus) v0.1.7 with our configuration. Alerts go through [alerts-exporter](../alerts-exporter/README.md) instead.

| File | What it is |
|---|---|
| `config.yaml` | Broker, topic, and which JSON field becomes which metric |
| `deployment.yaml` | The pod |
| `service.yaml` | Internal service, port 9641 |

## Message format

Topic `zeroinfra/nodes/<node_id>/metrics`, every 5 minutes. The counters cover **the last 5 minutes**; they are not totals.

```json
{
  "messages_received": 4, "messages_sent": 2, "connected_nodes": 3,
  "alerts_sent": 0, "alerts_received": 1,
  "messages_relayed": 7, "tx_dropped": 0, "channel_utilization": 4.57,
  "gps": { "latitude": 41.388812, "longitude": 2.113045 }
}
```

| Field | Metric | Meaning |
|---|---|---|
| `messages_received` | `zeroinfra_node_messages_received` | Messages received |
| `messages_sent` | `zeroinfra_node_messages_sent` | Messages sent |
| `connected_nodes` | `zeroinfra_node_connected_nodes` | Other nodes heard |
| `alerts_sent` | `zeroinfra_node_alerts_sent` | Alerts raised by this node |
| `alerts_received` | `zeroinfra_node_alerts_received` | Alerts received from other nodes |
| `messages_relayed` * | `zeroinfra_node_messages_relayed` | Packets relayed for other nodes |
| `tx_dropped` * | `zeroinfra_node_tx_dropped` | Packets dropped |
| `channel_utilization` * | `zeroinfra_node_channel_utilization_percent` | Radio channel in use (%) |
| `gps.latitude`, `gps.longitude` * | `zeroinfra_node_gps_latitude`, `zeroinfra_node_gps_longitude` | Position |

\* Optional. If it is missing, that metric is not updated.

The node id is in the `sensor` label. A node that stops reporting is dropped after 15 minutes (`cache.timeout`).

## Adding a metric

1. Add it to `metrics` in `config.yaml`. Nested fields use a dot: `gps.latitude`.
2. Run `kubectl apply -k ..` from this folder; the pod restarts by itself.
3. Add it to the [dashboard](../grafana/README.md#changing-the-dashboard) and to `simulator/node_simulator.py`.

Only numeric fields work, and only one topic pattern is supported.

## Checking it

```bash
kubectl -n monitoring logs deploy/mqtt2prometheus
kubectl -n monitoring port-forward svc/mqtt2prometheus 9641
curl -s localhost:9641/metrics | grep zeroinfra_node
```

Right after a restart there are no node metrics until each node sends its next report (up to 5 minutes).

The MQTT user comes from the secret `monitoring/mqtt-credentials`, which is optional while [authentication](../emqx/README.md#authentication) is disabled.
