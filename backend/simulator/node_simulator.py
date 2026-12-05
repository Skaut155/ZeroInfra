#!/usr/bin/env python3
"""Simulate ZeroInfra mesh nodes publishing metrics to EMQX.

Each simulated node publishes, every --interval seconds, a JSON payload to
    zeroinfra/nodes/<node_id>/metrics
with the counters for the last window and its GPS position, matching the
contract expected by mqtt2prometheus (see yaml-files/mqtt2prometheus/config.yaml):

    {"messages_received": 12, "messages_sent": 7, "unique_users": 3,
     "alerts_sent": 0, "alerts_received": 1,
     "gps": {"latitude": 41.3888, "longitude": 2.113, "altitude": 95}}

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

METERS_PER_DEG_LAT = 111_320


def offset(lat: float, lon: float, dx_m: float, dy_m: float) -> tuple[float, float]:
    """Move a coordinate dx_m meters east and dy_m meters north."""
    new_lat = lat + dy_m / METERS_PER_DEG_LAT
    new_lon = lon + dx_m / (METERS_PER_DEG_LAT * math.cos(math.radians(lat)))
    return new_lat, new_lon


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


@dataclass
class SimulatedNode:
    node_id: str
    latitude: float
    longitude: float
    altitude: float
    # How busy this node is in general (some nodes sit in crowded places).
    activity: float = field(default_factory=lambda: random.uniform(0.5, 2.0))
    users: int = field(default_factory=lambda: random.randint(0, 4))
    # Remaining reports during which this node is in an emergency.
    emergency_left: int = 0

    def step(self, emergency_probability: float) -> dict:
        """Advance the simulation one window and return the payload to publish."""
        # Users connect / disconnect slowly.
        self.users = max(0, self.users + random.choice([-1, 0, 0, 0, 1]))

        # Occasionally an emergency starts and lasts a few windows.
        if self.emergency_left == 0 and random.random() < emergency_probability:
            self.emergency_left = random.randint(1, 4)
            log.info("%s: emergency started (%d windows)", self.node_id, self.emergency_left)

        in_emergency = self.emergency_left > 0
        if in_emergency:
            self.emergency_left -= 1

        traffic = self.activity * (1 + self.users) * (3 if in_emergency else 1)
        alerts_sent = poisson(1.5) if in_emergency and self.users > 0 else 0
        # Alerts from other nodes are relayed across the mesh.
        alerts_received = poisson(0.3 + (2 if in_emergency else 0))

        # Small GPS drift.
        self.latitude, self.longitude = offset(
            self.latitude,
            self.longitude,
            random.uniform(-DRIFT_METERS, DRIFT_METERS),
            random.uniform(-DRIFT_METERS, DRIFT_METERS),
        )

        return {
            "messages_received": poisson(traffic * 2),
            "messages_sent": poisson(traffic),
            "unique_users": self.users,
            "alerts_sent": alerts_sent,
            "alerts_received": alerts_received,
            "gps": {
                "latitude": round(self.latitude, 6),
                "longitude": round(self.longitude, 6),
                "altitude": round(self.altitude + random.uniform(-1, 1), 1),
            },
        }


def create_nodes(count: int, prefix: str, seed: int | None) -> list[SimulatedNode]:
    rng = random.Random(seed)  # same seed -> same node positions every run
    nodes = []
    for i in range(1, count + 1):
        distance = SPREAD_METERS * math.sqrt(rng.random())
        angle = rng.uniform(0, 2 * math.pi)
        lat, lon = offset(CENTER_LAT, CENTER_LON, distance * math.cos(angle), distance * math.sin(angle))
        nodes.append(SimulatedNode(f"{prefix}-{i:02d}", lat, lon, altitude=rng.uniform(20, 150)))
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
    client = build_client(node.node_id, args, stop)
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
    p.add_argument("--username", help="MQTT username (EMQX currently allows anonymous)")
    p.add_argument("--password")
    p.add_argument("--nodes", type=int, default=5, help="number of simulated nodes")
    p.add_argument("--interval", type=float, default=300, help="seconds between reports (real nodes: 300)")
    p.add_argument("--prefix", default="sim", help="node id prefix, e.g. sim -> sim-01, sim-02...")
    p.add_argument("--emergency-probability", type=float, default=0.05,
                   help="chance per node and report that an emergency starts")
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
