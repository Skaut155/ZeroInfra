#!/usr/bin/env python3
"""Manually raise and resolve an SOS alert as node "sim-01".

You decide when the alert starts and when it ends. Each event is published at
that moment to
    zeroinfra/nodes/sim-01/alerts
in the format the backend expects (see yaml-files/alerts-exporter):

    {"kind": "alert" | "resolved", "origin": "sim-01", "id": "1a2b3c4d",
     "severity": 3, "latitude": 41.3888, "longitude": 2.113,
     "timestamp": 1796760000}

Commands (type them and press Enter):
    start [severity]   raise a new alert (severity 1-3, default 3)
    resolve            resolve (cancel) the active alert
    status             show the active alert
    quit               exit (asks whether to resolve an active alert first)

Usage:
    pip install -r requirements.txt
    python manual_alert.py
"""

from __future__ import annotations

import json
import random
import sys
import time

import paho.mqtt.client as mqtt

# --- Settings ----------------------------------------------------------------
BROKER_HOST = "nattech.fib.upc.edu"
BROKER_PORT = 40375
# MQTT credentials. Leave USERNAME empty ("") to connect anonymously.
USERNAME = "gateway"
PASSWORD = "EM05bOgEvc4sPDVSt6gMH0Hq"

NODE_ID = "sim-01"
# Where the alert happens. Set both to None to send the alert without a
# location (like a node with no GPS fix).
LATITUDE: float | None = 41.3888
LONGITUDE: float | None = 2.1130
DEFAULT_SEVERITY = 3
# -----------------------------------------------------------------------------

TOPIC = f"zeroinfra/nodes/{NODE_ID}/alerts"
HELP = """Commands:
  start [severity]   raise a new alert (severity 1-3, default 3)
  resolve            resolve (cancel) the active alert
  status             show the active alert
  quit               exit"""
PUBLISH_TIMEOUT = 10  # seconds to wait for the broker to confirm a publish


def connect() -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"zeroinfra-manual-alert-{NODE_ID}")
    if USERNAME:
        client.username_pw_set(USERNAME, PASSWORD)
    client.reconnect_delay_set(min_delay=1, max_delay=30)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"\n[!] Connection refused by the broker: {reason_code}")
        else:
            print(f"[+] Connected to {BROKER_HOST}:{BROKER_PORT} as "
                  f"{USERNAME or 'anonymous'}")

    def on_disconnect(client, userdata, flags, reason_code, properties):
        print(f"\n[!] Disconnected ({reason_code}), reconnecting...")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    print(f"Connecting to {BROKER_HOST}:{BROKER_PORT}...")
    client.connect_async(BROKER_HOST, BROKER_PORT, keepalive=60)
    client.loop_start()

    deadline = time.monotonic() + 15
    while not client.is_connected() and time.monotonic() < deadline:
        time.sleep(0.2)
    if not client.is_connected():
        client.loop_stop()
        sys.exit(f"[!] Could not connect to {BROKER_HOST}:{BROKER_PORT} "
                 "(check host, port, username and password).")
    return client


def publish(client: mqtt.Client, kind: str, alert: dict) -> bool:
    """Publish an alert event (QoS 1) and wait until the broker confirms it."""
    payload = {"kind": kind, **alert, "timestamp": int(time.time())}
    if not client.is_connected():
        print("[!] Not connected to the broker, nothing was sent. Try again.")
        return False
    info = client.publish(TOPIC, json.dumps(payload), qos=1)
    try:
        info.wait_for_publish(timeout=PUBLISH_TIMEOUT)
    except (ValueError, RuntimeError) as e:
        print(f"[!] Publish failed: {e}")
        return False
    if not info.is_published():
        print("[!] The broker did not confirm the message in time.")
        return False
    print(f"[>] {TOPIC}  {json.dumps(payload)}")
    return True


def new_alert(severity: int) -> dict:
    alert = {
        "origin": NODE_ID,
        "id": f"{random.getrandbits(32):08x}",
        "severity": severity,
    }
    if LATITUDE is not None and LONGITUDE is not None:
        alert["latitude"] = LATITUDE
        alert["longitude"] = LONGITUDE
    return alert


def main() -> None:
    client = connect()
    active: dict | None = None
    print(HELP)

    try:
        while True:
            state = f"ALERT {active['id']} ACTIVE" if active else "no active alert"
            try:
                line = input(f"\n[{NODE_ID} | {state}] > ").strip().lower()
            except EOFError:
                line = "quit"
            cmd, *args = line.split() or [""]

            if cmd in ("start", "s"):
                if active:
                    print(f"[!] Alert {active['id']} is already active; "
                          "resolve it first.")
                    continue
                severity = DEFAULT_SEVERITY
                if args:
                    if not args[0].isdigit() or not 1 <= int(args[0]) <= 3:
                        print("[!] Severity must be 1, 2 or 3.")
                        continue
                    severity = int(args[0])
                alert = new_alert(severity)
                if publish(client, "alert", alert):
                    active = alert
                    print(f"[+] Alert {alert['id']} raised (severity {severity}).")

            elif cmd in ("resolve", "r", "end", "stop"):
                if not active:
                    print("[!] There is no active alert.")
                    continue
                if publish(client, "resolved", active):
                    print(f"[+] Alert {active['id']} resolved.")
                    active = None

            elif cmd in ("status", "st"):
                print(json.dumps(active, indent=2) if active else "No active alert.")

            elif cmd in ("quit", "q", "exit"):
                if active:
                    try:
                        answer = input(f"Alert {active['id']} is still active. "
                                       "Resolve it before exiting? [Y/n] ").strip().lower()
                    except EOFError:
                        answer = "y"
                    if answer in ("", "y", "yes"):
                        publish(client, "resolved", active)
                break

            elif cmd:
                print(HELP)
    except KeyboardInterrupt:
        print()
        if active:
            print(f"[!] Exiting with alert {active['id']} still active "
                  "(it was not resolved).")
    finally:
        client.on_disconnect = None  # leaving on purpose: no "reconnecting" message
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
