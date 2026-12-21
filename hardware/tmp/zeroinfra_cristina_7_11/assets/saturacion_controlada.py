#!/usr/bin/env python3
"""Tráfico experimental LoRa: mensajes de texto o EMG1, con CSV de envíos.

Uso exclusivamente controlado, con límite de tasa. Dry-run por defecto.
"""
import argparse
import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import random
import struct
import sys
import time


def make_emg(origin, index, severity, text):
    if not 0 < origin <= 0xffffffff:
        raise ValueError('NodeNum origen inválido')
    payload = text.encode('utf-8')
    if not 1 <= len(payload) <= 120:
        raise ValueError('EMG1: texto debe ocupar 1..120 bytes UTF-8 (margen para firma)')
    return struct.pack('<4sBBBBIII', b'EMG1', 1, 1, severity, 0,
                       random.randint(1, 0xffffffff), int(time.time()) + 3600,
                       origin) + payload


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', required=True)
    ap.add_argument('--mode', choices=['text', 'emg1'], default='text')
    ap.add_argument('--rate', type=int, default=2, help='Mensajes por minuto, 1..10')
    ap.add_argument('--minutes', type=float, default=1)
    ap.add_argument('--origin', type=lambda v: int(v, 0), help='NodeNum para EMG1 (0x...)')
    ap.add_argument('--severity', type=int, choices=[1, 2, 3], default=3)
    ap.add_argument('--channel', type=int, default=0)
    ap.add_argument('--csv', default='saturacion_zero_infra.csv')
    ap.add_argument('--send', action='store_true', help='Sin --send solo simula')
    ap.add_argument('--confirmed-lab', action='store_true', help='Confirmar canal privado de laboratorio si se envían EMG1')
    a = ap.parse_args(argv)
    if not a.port.startswith('/dev/'):
        ap.error('El puerto debe estar bajo /dev/')
    if not 1 <= a.rate <= 10 or not 0 < a.minutes <= 10:
        ap.error('Límites de prueba: 1..10 mensajes/min y máximo 10 min')
    if not 0 <= a.channel <= 7:
        ap.error('Canal inválido')
    if a.mode == 'emg1' and a.origin is None:
        ap.error('Para EMG1 indica --origin 0x... con el NodeNum real de la placa')
    if a.mode == 'emg1' and a.send and not a.confirmed_lab:
        ap.error('Usa --confirmed-lab para declarar que el SOS de prueba se envía en un canal privado de laboratorio')
    total = max(1, math.ceil(a.rate * a.minutes))
    print(f'{total} mensajes {a.mode} / {a.minutes} minuto(s) / tasa {a.rate} por minuto')
    if not a.send:
        print('DRY-RUN. Usa --send para transmitir. Ningún mensaje enviado.')
        return 0
    try:
        from meshtastic.serial_interface import SerialInterface
        from meshtastic.protobuf.portnums_pb2 import PortNum
    except ImportError as e:
        print('Falta el cliente Python Meshtastic compatible:', e, file=sys.stderr)
        return 2
    iface = SerialInterface(devPath=a.port)
    output = Path(a.csv)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output.open('w', newline='', encoding='utf-8') as file:
            out = csv.writer(file)
            out.writerow(['timestamp_utc','seq','mode','packet_id','payload_len','status','error'])
            next_at = time.monotonic()
            for i in range(total):
                delta = next_at - time.monotonic()
                if delta > 0:
                    time.sleep(delta)
                now = datetime.now(timezone.utc).isoformat()
                ident = ''
                size = 0
                status, error = 'ok', ''
                try:
                    msg = f'PRUEBA ZeroInfra carga {i+1}/{total} (no emergencia real)'
                    if a.mode == 'text':
                        size = len(msg.encode('utf-8'))
                        packet = iface.sendText(msg, destinationId='^all', wantAck=False,
                                               channelIndex=a.channel)
                    else:
                        frame = make_emg(a.origin, i, a.severity, msg)
                        size = len(frame)
                        packet = iface.sendData(frame, destinationId='^all',
                                                portNum=PortNum.PRIVATE_APP, wantAck=False,
                                                channelIndex=a.channel)
                    ident = str(getattr(packet, 'id', '') or '')
                except Exception as exc:
                    status, error = 'error', str(exc)
                out.writerow([now, i+1, a.mode, ident, size, status, error])
                file.flush()
                print(f'{i+1}/{total}: {status}, bytes aplicación={size}, id={ident}', flush=True)
                if status != 'ok':
                    print('Envio fallido, se detiene:', error, file=sys.stderr)
                    return 1
                next_at += 60.0 / a.rate
    finally:
        iface.close()
    print('CSV escrito en', output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
