#!/usr/bin/env python3
"""Simulate ZeroInfra mesh nodes publishing metrics and alerts to EMQX.

Each simulated node publishes, every --interval seconds, a JSON payload to
    zeroinfra/nodes/<node_id>/metrics
with the counters for the last window and its GPS position, matching the
contract expected by mqtt2prometheus (see yaml-files/mqtt2prometheus/config.yaml):

    {"messages_received": 4, "messages_sent": 2, "connected_nodes": 3,
     "alerts_sent": 0, "alerts_received": 1, "messages_relayed": 7,
     "tx_dropped": 0, "channel_utilization": 4.57,
     "gps": {"latitude": 41.388812, "longitude": 2.113045}}

When a node's emergency starts it raises an SOS alert, and when it ends the
alert is resolved. Both are published at that moment to
    zeroinfra/nodes/<node_id>/alerts
by the originating node AND by every node in radio range that relays it, like
the real gateways do (see yaml-files/alerts-exporter):

    {"kind": "alert" | "resolved", "origin": "<origin node id>", "id": "1a2b3c4d",
     "severity": 3, "latitude": 41.5, "longitude": 2.25, "timestamp": 1796760000}

Every node has its own MQTT connection (client id "zeroinfra-<node_id>") and
runs in its own thread, starting at a random offset inside the interval so
nodes don't all publish at the same instant. Each connection reconnects
automatically on its own.

Usage:
    pip install -r requirements.txt
    python node_simulator.py                      # 5 nodes, every 5 minutes
    python node_simulator.py --nodes 10 --interval 30
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import math
import random
import signal
import threading
import time
from dataclasses import dataclass, field

import paho.mqtt.client as mqtt

log = logging.getLogger("node-simulator")

# Centre of the simulated deployment (Campus Nord UPC, Barcelona).
CENTER_LAT = 41.3888
CENTER_LON = 2.1130
# Nodes are placed randomly within this radius of the centre.
SPREAD_METERS = 1500
# Max distance a node drifts per report (nodes are mostly static).
DRIFT_METERS = 5
# Nodes closer than this hear each other (and relay each other's alerts).
RADIO_RANGE_METERS = 1200
# Fraction of reports sent without radio stats / without GPS, like a real
# node whose board hasn't sent them yet.
MISSING_STATS_PROBABILITY = 0.05
MISSING_GPS_PROBABILITY = 0.1

METERS_PER_DEG_LAT = 111_320


def offset(lat: float, lon: float, dx_m: float, dy_m: float) -> tuple[float, float]:
    """Move a coordinate dx_m meters east and dy_m meters north."""
    new_lat = lat + dy_m / METERS_PER_DEG_LAT
    new_lon = lon + dx_m / (METERS_PER_DEG_LAT * math.cos(math.radians(lat)))
    return new_lat, new_lon


def distance_m(a: "SimulatedNode", b: "SimulatedNode") -> float:
    dy = (a.latitude - b.latitude) * METERS_PER_DEG_LAT
    dx = (a.longitude - b.longitude) * METERS_PER_DEG_LAT * math.cos(math.radians(a.latitude))
    return math.hypot(dx, dy)


def poisson(lam: float) -> int:
    """Poisson-distributed integer (Knuth); fine for the small means used here."""
    if lam <= 0:
        return 0
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= random.random()
        if p <= limit:
            return k
        k += 1


_alert_ids = itertools.count(random.SystemRandom().randrange(1 << 32))


@dataclass
class SimulatedNode:
    node_id: str
    latitude: float
    longitude: float
    # How busy this node is in general (some nodes sit in crowded places).
    activity: float = field(default_factory=lambda: random.uniform(0.5, 2.0))
    users: int = field(default_factory=lambda: random.randint(0, 4))
    # Remaining reports during which this node is in an emergency.
    emergency_left: int = 0
    # Alert raised by this node's current emergency (None when there is none).
    alert: dict | None = None
    # Nodes in radio range (filled by create_nodes) and the MQTT client
    # (set by run_node), used to relay alerts like a real mesh.
    neighbours: list["SimulatedNode"] = field(default_factory=list, repr=False)
    client: mqtt.Client | None = field(default=None, repr=False)
    # Alerts from other nodes heard during the current window.
    alerts_heard: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def publish_alert(self, alert: dict, kind: str) -> None:
        """Publish an alert event as this node (own alert or relayed)."""
        if self.client is None or not self.client.is_connected():
            log.warning("%s: not connected, alert %s not reported", self.node_id, alert["id"])
            return
        payload = {"kind": kind, **alert, "timestamp": int(time.time())}
        self.client.publish(f"zeroinfra/nodes/{self.node_id}/alerts", json.dumps(payload), qos=1)
        log.debug("%s alerts %s", self.node_id, payload)

    def broadcast_alert(self, kind: str) -> None:
        """This node's alert (or its resolution) reaches its neighbours, and
        every gateway that sees it reports it."""
        alert = self.alert
        self.publish_alert(alert, kind)
        for n in self.neighbours:
            if random.random() < 0.9:  # radio isn't perfect
                n.publish_alert(alert, kind)
                if kind == "alert":
                    with n.lock:
                        n.alerts_heard += 1

    def step(self, emergency_probability: float) -> dict:
        """Advance the simulation one window and return the payload to publish."""
        # Users connect / disconnect slowly.
        self.users = max(0, self.users + random.choice([-1, 0, 0, 0, 1]))

        alerts_sent = 0
        # An ongoing emergency ends: its alert is resolved.
        if self.emergency_left == 0 and self.alert is not None:
            log.info("%s: emergency over, alert %s resolved", self.node_id, self.alert["id"])
            self.broadcast_alert("resolved")
            self.alert = None
        # Occasionally an emergency starts and lasts a few windows.
        if self.emergency_left == 0 and random.random() < emergency_probability:
            self.emergency_left = random.randint(1, 4)
            self.alert = {
                "origin": self.node_id,
                "id": f"{next(_alert_ids) & 0xFFFFFFFF:08x}",
                "severity": random.randint(1, 3),
            }
            if random.random() > MISSING_GPS_PROBABILITY:
                lat, lon = offset(self.latitude, self.longitude,
                                  random.uniform(-200, 200), random.uniform(-200, 200))
                self.alert.update(latitude=round(lat, 6), longitude=round(lon, 6))
            log.info("%s: emergency started (%d windows), alert %s severity %d",
                     self.node_id, self.emergency_left, self.alert["id"], self.alert["severity"])
            self.broadcast_alert("alert")
            alerts_sent = 1

        in_emergency = self.emergency_left > 0
        if in_emergency:
            self.emergency_left -= 1

        traffic = self.activity * (1 + self.users) * (3 if in_emergency else 1)
        with self.lock:
            alerts_received, self.alerts_heard = self.alerts_heard, 0
        connected = sum(1 for n in self.neighbours if random.random() < 0.9)
        relayed = poisson(traffic * connected * 0.8)

        # Small GPS drift.
        self.latitude, self.longitude = offset(
            self.latitude,
            self.longitude,
            random.uniform(-DRIFT_METERS, DRIFT_METERS),
            random.uniform(-DRIFT_METERS, DRIFT_METERS),
        )

        payload = {
            "messages_received": poisson(traffic * 2),
            "messages_sent": poisson(traffic),
            "connected_nodes": connected,
            "alerts_sent": alerts_sent,
            "alerts_received": alerts_received,
        }
        if random.random() > MISSING_STATS_PROBABILITY:
            payload["messages_relayed"] = relayed
            payload["tx_dropped"] = poisson(relayed * 0.03)
            payload["channel_utilization"] = round(min(100.0, 1.5 + relayed * 0.4 + random.uniform(0, 1)), 2)
        if random.random() > MISSING_GPS_PROBABILITY:
            payload["gps"] = {"latitude": round(self.latitude, 6), "longitude": round(self.longitude, 6)}
        return payload


def create_nodes(count: int, prefix: str, seed: int | None) -> list[SimulatedNode]:
    rng = random.Random(seed)  # same seed -> same node positions every run
    nodes = []
    for i in range(1, count + 1):
        distance = SPREAD_METERS * math.sqrt(rng.random())
        angle = rng.uniform(0, 2 * math.pi)
        lat, lon = offset(CENTER_LAT, CENTER_LON, distance * math.cos(angle), distance * math.sin(angle))
        nodes.append(SimulatedNode(f"{prefix}-{i:02d}", lat, lon))
    for a in nodes:
        a.neighbours = [b for b in nodes if b is not a and distance_m(a, b) <= RADIO_RANGE_METERS]
    return nodes


def build_client(node_id: str, args: argparse.Namespace, stop: threading.Event) -> mqtt.Client:
    # Stable client id per node, like a real device. Note: running two
    # simulators with the same --prefix makes them kick each other off EMQX.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"zeroinfra-{node_id}")
    if args.username:
        client.username_pw_set(args.username, args.password)
    client.reconnect_delay_set(min_delay=1, max_delay=60)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("%s: connection refused: %s", node_id, reason_code)
        else:
            log.info("%s: connected to %s:%d", node_id, args.host, args.port)

    def on_disconnect(client, userdata, flags, reason_code, properties):
        if not stop.is_set():
            log.warning("%s: disconnected (%s), reconnecting...", node_id, reason_code)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    return client


def run_node(node: SimulatedNode, args: argparse.Namespace, stop: threading.Event) -> None:
    """Connect one node to the broker and publish its reports until stopped."""
    client = node.client = build_client(node.node_id, args, stop)
    topic = f"zeroinfra/nodes/{node.node_id}/metrics"

    # connect_async + loop_start: paho's network thread connects and keeps
    # reconnecting in the background, so a broker outage never kills the node.
    client.connect_async(args.host, args.port, keepalive=60)
    client.loop_start()
    try:
        # Random phase so the nodes' reports are spread over the interval.
        if stop.wait(random.uniform(0, args.interval)):
            return
        while not stop.is_set():
            started = time.monotonic()
            if client.is_connected():
                payload = node.step(args.emergency_probability)
                client.publish(topic, json.dumps(payload), qos=1)
                log.debug("%s %s", topic, payload)
            else:
                log.warning("%s: not connected, skipping this report", node.node_id)
            stop.wait(max(0.0, args.interval - (time.monotonic() - started)))
    finally:
        client.disconnect()
        client.loop_stop()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="nattech.fib.upc.edu")
    p.add_argument("--port", type=int, default=40375)
    p.add_argument("--username", help="MQTT username (the 'gateway' user)")
    p.add_argument("--password")
    p.add_argument("--nodes", type=int, default=5, help="number of simulated nodes")
    p.add_argument("--interval", type=float, default=300, help="seconds between reports (real nodes: 300)")
    p.add_argument("--prefix", default="sim", help="node id prefix, e.g. sim -> sim-01, sim-02...")
    p.add_argument("--emergency-probability", type=float, default=0.05,
                   help="chance per node and report that an emergency (SOS alert) starts")
    p.add_argument("--seed", type=int, default=42, help="seed for node positions")
    p.add_argument("-v", "--verbose", action="store_true", help="log every published payload")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    nodes = create_nodes(args.nodes, args.prefix, args.seed)

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    log.info("Simulating %d nodes (one connection each), one report every %.0fs. Ctrl+C to stop.",
             len(nodes), args.interval)
    threads = [
        threading.Thread(target=run_node, args=(node, args, stop), name=node.node_id, daemon=True)
        for node in nodes
    ]
    for t in threads:
        t.start()

    # Signals are only delivered to the main thread: wait here until one arrives.
    while not stop.is_set():
        stop.wait(1)
    log.info("Stopping...")
    for t in threads:
        t.join(timeout=5)


if __name__ == "__main__":
    main()
