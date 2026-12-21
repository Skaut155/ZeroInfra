#!/usr/bin/env python3
"""Lee por USB la telemetría local Meshtastic (PhoneAPI), sin emitir por LoRa.

Requiere pyserial y los protobuf de meshtastic-python (probado de forma estructural
contra meshtastic-python 2.7.x; no probado con la placa del usuario).

El monitor abre una conexión Protobuf, espera la configuración y observa los
MeshPacket con TELEMETRY_APP/LOCAL_STATS y DEVICE_METRICS o POSITION_APP.
No cambia ajustes ni envía paquetes LoRa, y no publica a MQTT.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

MAGIC = b"\x94\xc3"
MAX_FRAME_LENGTH = 4096
PORT_TELEMETRY = 67
PORT_POSITION = 3


def unpack_frames(buffer: bytearray):
    """Extrae tramas Meshtastic completas; tolera bytes sueltos de logging serie."""
    frames = []
    while True:
        start = buffer.find(MAGIC)
        if start < 0:
            if buffer[-1:] == MAGIC[:1]:
                buffer[:] = MAGIC[:1]
            else:
                buffer.clear()
            return frames
        if start:
            del buffer[:start]
        if len(buffer) < 4:
            return frames
        length = int.from_bytes(buffer[2:4], 'big')
        if length == 0 or length > MAX_FRAME_LENGTH:
            del buffer[:1]
            continue
        total = length + 4
        if len(buffer) < total:
            return frames
        frames.append(bytes(buffer[4:total]))
        del buffer[:total]


def make_config_request(mesh_pb2, nonce: int) -> bytes:
    body = mesh_pb2.ToRadio(want_config_id=nonce).SerializeToString()
    return MAGIC + len(body).to_bytes(2, 'big') + body


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def format_telemetry(telemetry):
    kind = telemetry.WhichOneof('variant')
    if kind == 'local_stats':
        s = telemetry.local_stats
        return 'LocalStats', {
            'uptime_seconds': s.uptime_seconds,
            'num_packets_tx': s.num_packets_tx,
            'num_packets_rx': s.num_packets_rx,
            'num_packets_rx_bad': s.num_packets_rx_bad,
            'num_rx_dupe': s.num_rx_dupe,
            'num_tx_relay': s.num_tx_relay,
            'num_tx_relay_canceled': s.num_tx_relay_canceled,
            'num_tx_dropped': s.num_tx_dropped,
            'num_online_nodes': s.num_online_nodes,
            'num_total_nodes': s.num_total_nodes,
            'channel_utilization': round(s.channel_utilization, 4),
            'air_util_tx': round(s.air_util_tx, 4),
            'noise_floor': s.noise_floor,
        }
    if kind == 'device_metrics':
        m = telemetry.device_metrics
        return 'DeviceMetrics', {
            'battery_level': m.battery_level,
            'voltage': round(m.voltage, 4),
            'channel_utilization': round(m.channel_utilization, 4),
            'air_util_tx': round(m.air_util_tx, 4),
            'uptime_seconds': m.uptime_seconds,
        }
    return None, None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', required=True, help='Puerto USB, p. ej. /dev/ttyACM0')
    p.add_argument('--duration', type=int, default=420,
                   help='Segundos de observación (por defecto 420 = 7 min tras el parche)')
    p.add_argument('--csv', help='CSV de muestras opcional, p. ej. metricas_usb.csv')
    args = p.parse_args(argv)
    if args.duration < 1:
        p.error('--duration debe ser positivo')

    try:
        import serial
        from google.protobuf.message import DecodeError
        from meshtastic.protobuf import mesh_pb2, telemetry_pb2
    except ImportError as e:
        print('Faltan dependencias. Activa ~/meshtastic-test y comprueba pyserial, protobuf y meshtastic.', file=sys.stderr)
        print(str(e), file=sys.stderr)
        return 2

    csv_file = None
    writer = None
    if args.csv:
        outfile = Path(args.csv)
        outfile.parent.mkdir(parents=True, exist_ok=True)
        csv_file = outfile.open('w', newline='', encoding='utf-8')
        writer = csv.DictWriter(csv_file, fieldnames=['timestamp_utc', 'type', 'values_json'])
        writer.writeheader()

    stats = {'LocalStats': 0, 'DeviceMetrics': 0, 'Position': 0}
    valid_frames = 0
    invalid_frames = 0
    config_complete = False
    nonce = 1
    start = time.monotonic()
    end = start + args.duration

    def report(kind, values):
        stats[kind] += 1
        timestamp = utc_now()
        print(f'{timestamp} {kind}: {json.dumps(values, sort_keys=True, ensure_ascii=False)}', flush=True)
        if writer:
            writer.writerow({'timestamp_utc': timestamp, 'type': kind,
                             'values_json': json.dumps(values, sort_keys=True, ensure_ascii=False)})
            csv_file.flush()

    try:
        with serial.Serial(args.port, 115200, timeout=0.5, write_timeout=2, exclusive=True) as serial_port:
            serial_port.reset_input_buffer()
            serial_port.write(b'\x94' * 4)
            time.sleep(0.1)
            serial_port.write(make_config_request(mesh_pb2, nonce))
            serial_port.flush()
            print('Conectado. Esperando configuración y TELEMETRY_APP por USB (sin enviar LoRa).', flush=True)
            print(f'Observando durante {args.duration} segundos. Ctrl+C para terminar.', flush=True)
            buf = bytearray()
            while time.monotonic() < end:
                block = serial_port.read(1024)
                if not block:
                    continue
                buf.extend(block)
                for raw in unpack_frames(buf):
                    msg = mesh_pb2.FromRadio()
                    try:
                        msg.ParseFromString(raw)
                    except DecodeError:
                        invalid_frames += 1
                        continue
                    valid_frames += 1
                    kind = msg.WhichOneof('payload_variant')
                    if kind == 'config_complete_id':
                        if msg.config_complete_id == nonce:
                            config_complete = True
                            print('Handshake Protobuf OK (config_complete_id).', flush=True)
                        continue
                    if kind != 'packet' or not msg.packet.HasField('decoded'):
                        continue
                    decoded = msg.packet.decoded
                    if decoded.portnum == PORT_TELEMETRY:
                        telemetry = telemetry_pb2.Telemetry()
                        try:
                            telemetry.ParseFromString(decoded.payload)
                        except DecodeError:
                            invalid_frames += 1
                            continue
                        label, values = format_telemetry(telemetry)
                        if label:
                            report(label, values)
                    elif decoded.portnum == PORT_POSITION:
                        position = mesh_pb2.Position()
                        try:
                            position.ParseFromString(decoded.payload)
                        except DecodeError:
                            invalid_frames += 1
                            continue
                        # Zero puede significar ausencia de fix. No inventar ubicación.
                        if position.latitude_i and position.longitude_i:
                            values = {
                                'latitude': round(position.latitude_i / 1e7, 7),
                                'longitude': round(position.longitude_i / 1e7, 7),
                            }
                            if position.HasField('altitude'):
                                values['altitude_m'] = position.altitude
                            report('Position', values)
    except KeyboardInterrupt:
        print('\nObservación detenida manualmente.')
    except (OSError, ValueError) as e:
        print(f'ERROR de puerto/lectura: {e}', file=sys.stderr)
        return 2
    finally:
        if csv_file:
            csv_file.close()

    print('\nResumen:', flush=True)
    print(f'  Handshake completado: {config_complete}')
    print(f'  Tramas Protobuf válidas: {valid_frames}; errores: {invalid_frames}')
    for key, n in stats.items():
        print(f'  {key}: {n} muestras')
    if not stats['LocalStats']:
        print('  Sin LocalStats en esta captura: amplía --duration, comprueba firmware/PhoneAPI y cliente activo.')
    if not config_complete:
        print('  No se confirmó la configuración: interpreta los resultados con cautela.')
    return 0 if config_complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
