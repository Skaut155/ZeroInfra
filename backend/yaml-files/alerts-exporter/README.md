# alerts-exporter

Our own service. It receives the SOS alerts over MQTT, keeps track of which ones are active and exposes them to Prometheus. mqtt2prometheus can't do this: it doesn't support text fields as labels, or remove duplicates.

| File | What it is |
|---|---|
| `alerts_exporter.py` | The program. Python standard library only, so it runs on the official `python` image with nothing to build |
| `deployment.yaml` | Volume, pod and internal service (port 9642) |

## Message format

Topic `zeroinfra/nodes/<node_id>/alerts`, where `<node_id>` is the node that **reports** the alert and `origin` the one that raised it.

```json
{
  "kind": "alert", "origin": "1a21fd32", "id": "1a2b3c4d", "severity": 3,
  "latitude": 41.5, "longitude": 2.25, "timestamp": 1796760000
}
```

| Field | Required | Meaning |
|---|---|---|
| `kind` | yes | `alert` (raised) or `resolved` (ended) |
| `origin` | yes | Node that raised the alert |
| `id` | yes | Alert id. `origin` + `id` identify one alert |
| `severity` | no | 1 to 3 |
| `latitude`, `longitude` | no | Where it happened |
| `timestamp` | no | When it was raised, in Unix seconds. Arrival time if missing |

It also accepts an optional boolean, `verified`, which the app does not send. Invalid messages are logged, counted and ignored.

## Behaviour

- **Duplicates:** the same alert reported by several phones counts once; the number of reporters is kept.
- **Resolved is final:** a late `alert` message does not reopen a resolved alert.
- **Expiry:** an active alert with no news for 24 h becomes `expired`. A new report makes it active again.
- **History:** ended alerts stay in the metrics for 24 h and are forgotten after 7 days.
- **Restarts:** the state is saved to the volume (`/data/alerts.json`) before each message is confirmed. EMQX keeps the alerts that arrive while the service is down and delivers them when it returns.

## Metrics

| Metric | Labels | Meaning |
|---|---|---|
| `zeroinfra_alert_active` | `origin`, `id`, `severity` | 1 for each active alert |
| `zeroinfra_alert_latitude`, `zeroinfra_alert_longitude` | `origin`, `id` | Position of the active alerts |
| `zeroinfra_alert_issued_timestamp_seconds` | `origin`, `id`, `severity`, `status`, `verified` | When it was raised |
| `zeroinfra_alert_ended_timestamp_seconds` | `origin`, `id`, `status` | When it was resolved or expired |
| `zeroinfra_alert_reporters` | `origin`, `id` | How many nodes reported it |
| `zeroinfra_alerts_raised_total`, `zeroinfra_alerts_resolved_total` | | Counters since the service started |
| `zeroinfra_alert_messages_total` | `kind` (`alert`, `resolved`, `invalid`) | Messages received, including duplicates |
| `zeroinfra_alerts_exporter_mqtt_connected` | | 1 while connected to EMQX |

## Settings

Environment variables in `deployment.yaml`:

| Variable | Default | |
|---|---|---|
| `MQTT_HOST`, `MQTT_PORT` | EMQX internal service, 1883 | |
| `MQTT_USER`, `MQTT_PASSWORD` | empty | From the secret `alerts-exporter-mqtt`, optional while [authentication](../emqx/README.md#authentication) is disabled |
| `MQTT_CLIENT_ID` | `zeroinfra-alerts-exporter` | Identifies the session in EMQX |
| `MQTT_TOPIC` | `zeroinfra/nodes/+/alerts` | |
| `STATE_FILE` | `/data/alerts.json` | |
| `ACTIVE_TTL_SECONDS` | 86400 (24 h) | Expiry |
| `KEEP_RECENT_SECONDS` | 86400 (24 h) | How long ended alerts stay visible |
| `FORGET_AFTER_SECONDS` | 604800 (7 days) | |
| `LISTEN_PORT`, `LOG_LEVEL` | 9642, `INFO` | |

Keep `replicas: 1`: two copies would share the same client id and keep disconnecting each other.

## Checking it

```bash
kubectl -n monitoring logs deploy/alerts-exporter
kubectl -n monitoring port-forward svc/alerts-exporter 9642
curl -s localhost:9642/metrics | grep zeroinfra_alert
```

To raise a test alert, use `simulator/manual_alert.py`.

## Changing the code

Edit `alerts_exporter.py` and run `kubectl apply -k ..` from this folder; the pod restarts and keeps its state. To try it locally first:

```bash
MQTT_HOST=localhost STATE_FILE=/tmp/alerts.json python alerts_exporter.py
```

If you point it at the production broker instead, **set a different `MQTT_CLIENT_ID`**. With the default one it would disconnect the real service and take its alerts.
