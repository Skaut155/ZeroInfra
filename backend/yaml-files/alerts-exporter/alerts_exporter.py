#!/usr/bin/env python3
"""ZeroInfra alerts exporter: MQTT alert events -> Prometheus metrics.

Subscribes to  zeroinfra/nodes/<node_id>/alerts  where gateways publish, at
the moment it happens, every SOS alert they see (their own or relayed) and its
cancellation:

    {"kind": "alert" | "resolved", "origin": "1a21fd32", "id": "1a2b3c4d",
     "severity": 3, "latitude": 41.5, "longitude": 2.25,   # position optional
     "verified": true,                                       # optional
     "timestamp": 1796760000}

The same alert is usually reported by several gateways, so alerts are
de-duplicated by (origin, id). Once resolved, an alert stays resolved: late
"alert" reports (e.g. from a phone that was offline and flushes its queue)
don't re-open it.

State is saved to STATE_FILE after every change, so a restart doesn't forget
active alerts; the MQTT session is persistent (clean session = false, QoS 1),
so EMQX keeps the alerts published while the exporter is down and delivers
them when it reconnects. Each message is acknowledged only after it is saved.

Only the Python standard library is used (a minimal MQTT 3.1.1 subscriber),
so it runs on the stock python image without building anything.

Exposed on :LISTEN_PORT/metrics:
  zeroinfra_alert_active{origin,id,severity}            1 per active alert
  zeroinfra_alert_latitude / _longitude{origin,id}      active alerts with position
  zeroinfra_alert_issued_timestamp_seconds{origin,id,severity,status,verified}
                                                        active + ended in the last KEEP_RECENT
  zeroinfra_alert_ended_timestamp_seconds{origin,id,status}
  zeroinfra_alert_reporters{origin,id}                  gateways that reported it
  zeroinfra_alerts_raised_total, zeroinfra_alerts_resolved_total
  zeroinfra_alert_messages_total{kind}                  raw messages (alert/resolved/invalid)
  zeroinfra_alerts_exporter_mqtt_connected
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import socket
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("alerts-exporter")


def env_seconds(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


MQTT_HOST = os.environ.get("MQTT_HOST", "emqx-listeners.default.svc.cluster.local")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USER", "")
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD", "")
MQTT_CLIENT_ID = os.environ.get("MQTT_CLIENT_ID", "zeroinfra-alerts-exporter")
MQTT_TOPIC = os.environ.get("MQTT_TOPIC", "zeroinfra/nodes/+/alerts")
MQTT_KEEPALIVE = int(os.environ.get("MQTT_KEEPALIVE", "60"))
LISTEN_PORT = int(os.environ.get("LISTEN_PORT", "9642"))
STATE_FILE = os.environ.get("STATE_FILE", "/data/alerts.json")
# An active alert with no news for this long is marked "expired".
ACTIVE_TTL = env_seconds("ACTIVE_TTL_SECONDS", 24 * 3600)
# Ended (resolved/expired) alerts stay visible in the metrics this long...
KEEP_RECENT = env_seconds("KEEP_RECENT_SECONDS", 24 * 3600)
# ...and are remembered (so late reports don't re-open them) this long.
FORGET_AFTER = env_seconds("FORGET_AFTER_SECONDS", 7 * 24 * 3600)
MAX_REPORTERS = 50

TOPIC_RE = re.compile(r"^zeroinfra/nodes/(?P<node>[^/]+)/alerts$")


# --------------------------------------------------------------------------
# Alert state
# --------------------------------------------------------------------------

class InvalidAlert(ValueError):
    pass


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InvalidAlert(f"{name} must be a number")
    return float(value)


def _ident(value, name: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)) or str(value) == "":
        raise InvalidAlert(f"{name} must be a non-empty string")
    return str(value).lower()


def parse_alert(payload: bytes) -> dict:
    """Validate an alert message; raises InvalidAlert."""
    try:
        msg = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InvalidAlert(f"not JSON: {e}") from None
    if not isinstance(msg, dict):
        raise InvalidAlert("not a JSON object")
    kind = msg.get("kind")
    if kind not in ("alert", "resolved"):
        raise InvalidAlert(f"kind must be 'alert' or 'resolved', got {kind!r}")
    out = {
        "kind": kind,
        "origin": _ident(msg.get("origin"), "origin"),
        "id": _ident(msg.get("id"), "id"),
        "severity": None,
        "latitude": None,
        "longitude": None,
        "verified": msg.get("verified") if isinstance(msg.get("verified"), bool) else None,
        "timestamp": None,
    }
    if msg.get("severity") is not None:
        out["severity"] = int(_number(msg["severity"], "severity"))
    if msg.get("timestamp") is not None:
        out["timestamp"] = _number(msg["timestamp"], "timestamp")
    lat, lon = msg.get("latitude"), msg.get("longitude")
    if lat is not None and lon is not None:
        lat, lon = _number(lat, "latitude"), _number(lon, "longitude")
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            out["latitude"], out["longitude"] = lat, lon
    return out


class AlertStore:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self.alerts: dict[str, dict] = {}
        self.counters = {"raised": 0, "resolved": 0}
        self.messages = {"alert": 0, "resolved": 0, "invalid": 0}
        self.load()

    # -- persistence -------------------------------------------------------
    def load(self) -> None:
        try:
            with open(self.path) as f:
                data = json.load(f)
            self.alerts = data.get("alerts", {})
            log.info("loaded %d alerts from %s", len(self.alerts), self.path)
        except FileNotFoundError:
            log.info("no state file at %s, starting empty", self.path)
        except (OSError, ValueError) as e:
            log.error("could not read %s (%s), starting empty", self.path, e)

    def save(self) -> None:
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"alerts": self.alerts}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    # -- updates -----------------------------------------------------------
    def handle(self, topic: str, payload: bytes, now: float | None = None) -> None:
        now = time.time() if now is None else now
        m = TOPIC_RE.match(topic)
        reporter = m.group("node") if m else topic
        with self.lock:
            try:
                msg = parse_alert(payload)
            except (InvalidAlert, ValueError, OverflowError) as e:
                self.messages["invalid"] += 1
                log.warning("invalid alert on %s: %s: %r", topic, e, payload[:200])
                return
            self.messages[msg["kind"]] += 1
            self._apply(msg, reporter, now)
            self._prune(now)
            self.save()

    def _apply(self, msg: dict, reporter: str, now: float) -> None:
        key = f"{msg['origin']}/{msg['id']}"
        ts = msg["timestamp"] if msg["timestamp"] is not None else now
        a = self.alerts.get(key)
        if a is None:
            a = self.alerts[key] = {
                "origin": msg["origin"], "id": msg["id"], "severity": msg["severity"],
                "latitude": None, "longitude": None, "verified": None,
                "issued": ts, "first_seen": now, "last_report": now,
                "status": "active", "ended": None, "reporters": [],
            }
            if msg["kind"] == "alert":
                self.counters["raised"] += 1
                log.info("new alert %s severity=%s from %s", key, msg["severity"], reporter)
        if reporter not in a["reporters"] and len(a["reporters"]) < MAX_REPORTERS:
            a["reporters"].append(reporter)
        a["last_report"] = now
        if msg["kind"] == "alert":
            a["issued"] = min(a["issued"], ts)
        if msg["severity"] is not None:
            a["severity"] = msg["severity"]
        if msg["latitude"] is not None:
            a["latitude"], a["longitude"] = msg["latitude"], msg["longitude"]
        if msg["verified"] is not None:
            a["verified"] = bool(a["verified"]) or msg["verified"]

        if msg["kind"] == "resolved" and a["status"] != "resolved":
            a["status"], a["ended"] = "resolved", now
            self.counters["resolved"] += 1
            log.info("alert %s resolved (reported by %s)", key, reporter)
        elif msg["kind"] == "alert" and a["status"] == "expired":
            a["status"], a["ended"] = "active", None
            log.info("alert %s active again", key)

    def _prune(self, now: float) -> None:
        for key, a in list(self.alerts.items()):
            if a["status"] == "active" and now - a["last_report"] > ACTIVE_TTL:
                a["status"], a["ended"] = "expired", now
                log.info("alert %s expired (no news for %.0fs)", key, ACTIVE_TTL)
            elif a["status"] != "active" and now - a["ended"] > FORGET_AFTER:
                del self.alerts[key]

    # -- exposition --------------------------------------------------------
    def render(self, connected: bool, now: float | None = None) -> str:
        now = time.time() if now is None else now
        with self.lock:
            before = {k: a["status"] for k, a in self.alerts.items()}
            self._prune(now)
            if before != {k: a["status"] for k, a in self.alerts.items()}:
                self.save()
            return self._render(connected, now)

    def _render(self, connected: bool, now: float) -> str:
        out: list[str] = []

        def family(name: str, mtype: str, help_: str, samples):
            out.append(f"# HELP {name} {help_}")
            out.append(f"# TYPE {name} {mtype}")
            for labels, value in samples:
                lbl = ",".join(f'{k}="{_escape(v)}"' for k, v in labels.items())
                out.append(f"{name}{{{lbl}}} {_fmt(value)}" if lbl else f"{name} {_fmt(value)}")

        active = [a for a in self.alerts.values() if a["status"] == "active"]
        recent = [a for a in self.alerts.values()
                  if a["status"] == "active" or now - a["ended"] <= KEEP_RECENT]
        ident = lambda a: {"origin": a["origin"], "id": a["id"]}  # noqa: E731
        sev = lambda a: "" if a["severity"] is None else str(a["severity"])  # noqa: E731

        family("zeroinfra_alert_active", "gauge", "1 for every active (not resolved) alert",
               [({**ident(a), "severity": sev(a)}, 1) for a in active])
        family("zeroinfra_alert_latitude", "gauge", "Last known latitude of an active alert",
               [(ident(a), a["latitude"]) for a in active if a["latitude"] is not None])
        family("zeroinfra_alert_longitude", "gauge", "Last known longitude of an active alert",
               [(ident(a), a["longitude"]) for a in active if a["longitude"] is not None])
        family("zeroinfra_alert_issued_timestamp_seconds", "gauge",
               "When the alert was issued (unix seconds); active and recently ended alerts",
               [({**ident(a), "severity": sev(a), "status": a["status"],
                  "verified": {None: "", True: "true", False: "false"}[a["verified"]]}, a["issued"])
                for a in recent])
        family("zeroinfra_alert_ended_timestamp_seconds", "gauge",
               "When the alert was resolved or expired (unix seconds)",
               [({**ident(a), "status": a["status"]}, a["ended"]) for a in recent
                if a["status"] != "active"])
        family("zeroinfra_alert_reporters", "gauge", "Number of gateways that reported the alert",
               [(ident(a), len(a["reporters"])) for a in recent])
        family("zeroinfra_alerts_raised_total", "counter",
               "New (de-duplicated) alerts seen since the exporter started",
               [({}, self.counters["raised"])])
        family("zeroinfra_alerts_resolved_total", "counter",
               "Alerts resolved since the exporter started", [({}, self.counters["resolved"])])
        family("zeroinfra_alert_messages_total", "counter",
               "Alert messages received from MQTT (before de-duplication)",
               [({"kind": k}, v) for k, v in self.messages.items()])
        family("zeroinfra_alerts_exporter_mqtt_connected", "gauge",
               "1 while connected and subscribed to the MQTT broker", [({}, int(connected))])
        return "\n".join(out) + "\n"


def _escape(v: str) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _fmt(v) -> str:
    return repr(float(v)) if isinstance(v, float) else str(v)


# --------------------------------------------------------------------------
# Minimal MQTT 3.1.1 subscriber (QoS 1, persistent session)
# --------------------------------------------------------------------------

class MqttError(Exception):
    pass


def _str(s: str) -> bytes:
    b = s.encode()
    return struct.pack("!H", len(b)) + b


def _packet(ptype: int, body: bytes) -> bytes:
    length, enc = len(body), bytearray()
    while True:
        byte, length = length % 128, length // 128
        enc.append(byte | (0x80 if length else 0))
        if not length:
            break
    return bytes([ptype]) + bytes(enc) + body


class MqttSubscriber:
    def __init__(self, on_message):
        self.on_message = on_message
        self.connected = False
        self.sock: socket.socket | None = None
        self.last_sent = 0.0

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise MqttError("connection closed by broker")
            buf += chunk
        return buf

    def _read_packet(self) -> tuple[int, bytes]:
        header = self._recv_exact(1)[0]
        mult, length = 1, 0
        for _ in range(4):
            byte = self._recv_exact(1)[0]
            length += (byte & 0x7F) * mult
            if not byte & 0x80:
                break
            mult *= 128
        return header, self._recv_exact(length) if length else b""

    def _send(self, data: bytes) -> None:
        self.sock.sendall(data)
        self.last_sent = time.monotonic()

    def _connect(self) -> None:
        self.sock = socket.create_connection((MQTT_HOST, MQTT_PORT), timeout=10)
        flags = 0x00  # clean session = 0: EMQX keeps our QoS 1 messages while we're away
        payload = _str(MQTT_CLIENT_ID)
        if MQTT_USER:
            flags |= 0x80
            payload += _str(MQTT_USER)
            if MQTT_PASSWORD:
                flags |= 0x40
                payload += _str(MQTT_PASSWORD)
        self._send(_packet(0x10, _str("MQTT") + bytes([4, flags]) +
                           struct.pack("!H", MQTT_KEEPALIVE) + payload))
        header, body = self._read_packet()
        if header >> 4 != 2 or len(body) != 2:
            raise MqttError("expected CONNACK")
        if body[1] != 0:
            reasons = {1: "bad protocol", 2: "client id rejected", 3: "server unavailable",
                       4: "bad username or password", 5: "not authorized"}
            raise MqttError(f"connection refused: {reasons.get(body[1], body[1])}")
        self._send(_packet(0x82, struct.pack("!H", 1) + _str(MQTT_TOPIC) + b"\x01"))
        # Queued messages may arrive before the SUBACK.
        while True:
            header, body = self._read_packet()
            if header >> 4 == 9:
                if body[2:3] == b"\x80":
                    raise MqttError(f"subscription to {MQTT_TOPIC} denied (check the ACL)")
                break
            self._dispatch(header, body)
        self.connected = True
        log.info("connected to %s:%d as %r, subscribed to %s",
                 MQTT_HOST, MQTT_PORT, MQTT_USER or None, MQTT_TOPIC)

    def _dispatch(self, header: int, body: bytes) -> None:
        if header >> 4 != 3:  # only PUBLISH matters; PINGRESP etc. are ignored
            return
        qos = (header >> 1) & 0x03
        tlen = struct.unpack("!H", body[:2])[0]
        topic = body[2:2 + tlen].decode("utf-8", "replace")
        pos = 2 + tlen
        pid = None
        if qos:
            pid = body[pos:pos + 2]
            pos += 2
        self.on_message(topic, body[pos:])
        if qos == 1:
            self._send(_packet(0x40, pid))          # PUBACK
        elif qos == 2:
            self._send(_packet(0x50, pid))          # PUBREC (we never ask for QoS 2)

    def run_forever(self) -> None:
        delay = 1
        while True:
            try:
                self._connect()
                delay = 1
                self.sock.settimeout(1)
                last_recv = time.monotonic()
                while True:
                    now = time.monotonic()
                    if now - self.last_sent >= MQTT_KEEPALIVE / 2:
                        self._send(b"\xc0\x00")     # PINGREQ
                    if now - last_recv > MQTT_KEEPALIVE * 1.5:
                        raise MqttError("broker stopped answering")
                    try:
                        header, body = self._read_packet()
                    except socket.timeout:
                        continue
                    last_recv = time.monotonic()
                    self._dispatch(header, body)
            except (OSError, MqttError) as e:
                log.error("MQTT: %s; reconnecting in %ds", e, delay)
            finally:
                self.connected = False
                if self.sock:
                    self.sock.close()
            time.sleep(delay)
            delay = min(delay * 2, 60)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def serve_http(store: AlertStore, mqtt: MqttSubscriber) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/metrics":
                body = store.render(mqtt.connected).encode()
                ctype = "text/plain; version=0.0.4; charset=utf-8"
            elif self.path == "/healthz":
                body, ctype = b"ok\n", "text/plain"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("", LISTEN_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("serving metrics on :%d/metrics", LISTEN_PORT)


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(message)s")
    store = AlertStore(STATE_FILE)
    mqtt = MqttSubscriber(store.handle)
    serve_http(store, mqtt)
    mqtt.run_forever()


if __name__ == "__main__":
    main()
