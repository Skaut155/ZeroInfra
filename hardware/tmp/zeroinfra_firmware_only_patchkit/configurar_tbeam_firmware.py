#!/usr/bin/env python3
"""Configura *el firmware en una T-Beam* por USB usando la CLI Meshtastic.

No cambia Flutter, proto, backend ni transmite mensajes de pruebas.
Por defecto solo enseña comandos. --apply los ejecuta de uno en uno.
"""
from __future__ import annotations

import argparse
import shlex
import shutil
import subprocess
import sys
import time


def commands(a: argparse.Namespace) -> list[list[str]]:
    prefix = [a.cli, '--port', a.port]
    result = [
        prefix + ['--set', 'telemetry.device_telemetry_enabled', 'true',
                  '--set', 'telemetry.device_update_interval', str(a.telemetry_seconds)],
        prefix + ['--set', 'mqtt.enabled', 'false'],
        prefix + ['--set', 'network.wifi_enabled', 'false'],
    ]
    if a.set_altitude_flags:
        # ADVERTENCIA: --pos-fields REEMPLAZA, no añade, los flags existentes.
        result.append(prefix + ['--pos-fields', 'ALTITUDE', 'ALTITUDE_MSL',
                                 'SPEED', 'HEADING', 'DOP', 'SATINVIEW'])
    return result


def run(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', required=True, help='Puerto USB, p. ej. /dev/ttyACM0')
    p.add_argument('--cli', default='meshtastic', help='Ejecutable de Meshtastic CLI')
    p.add_argument('--telemetry-seconds', type=int, default=300)
    p.add_argument('--set-altitude-flags', action='store_true',
                   help='REEMPLAZA los flags actuales de posición con ALTITUDE, ALTITUDE_MSL, SPEED, HEADING, DOP, SATINVIEW')
    p.add_argument('--pause', type=float, default=6.0, help='Espera entre comandos por posibles reinicios')
    p.add_argument('--apply', action='store_true', help='Aplicar realmente en la T-Beam')
    args = p.parse_args(argv)
    if not args.port.startswith('/dev/'):
        p.error('--port debe ser un dispositivo serie /dev/...')
    if not 60 <= args.telemetry_seconds <= 86400:
        p.error('--telemetry-seconds fuera de rango (60-86400)')
    if args.pause < 0:
        p.error('--pause no puede ser negativo')
    if args.set_altitude_flags:
        print('AVISO: --set-altitude-flags sustituye TODOS los flags actuales de posición; haz copia de su valor antes.')
    print('CONFIGURACIÓN PROPUESTA (MQTT e internet solo en Flutter):')
    cmds = commands(args)
    for i, cmd in enumerate(cmds, 1):
        print(f'{i}. {shlex.join(cmd)}')
    if not args.apply:
        print('DRY-RUN: nada se ha cambiado. Añade --apply para ejecutar.')
        print('Para inspeccionar antes: meshtastic --port', args.port, '--get position.position_flags')
        return 0
    if not shutil.which(args.cli):
        print('No encuentro la CLI Meshtastic. Instálala/activa tu entorno Python.', file=sys.stderr)
        return 2
    for i, cmd in enumerate(cmds, 1):
        print(f'Ejecutando {i}/{len(cmds)}...', flush=True)
        rc = subprocess.run(cmd, check=False).returncode
        if rc:
            print('ERROR: la CLI ha fallado. Puede haber cambios anteriores ya guardados.', file=sys.stderr)
            return rc
        if i < len(cmds) and args.pause:
            time.sleep(args.pause)
    print('Comandos ejecutados. COMPRUEBA los valores con --get y que Flutter siga conectando por BLE:')
    for name in ('telemetry.device_telemetry_enabled', 'telemetry.device_update_interval',
                 'mqtt.enabled', 'network.wifi_enabled', 'position.position_flags'):
        print(shlex.join([args.cli, '--port', args.port, '--get', name]))
    print('La telemetría por LoRa puede estar limitada por el rol, el canal y las políticas de tráfico.')
    return 0


if __name__ == '__main__':
    raise SystemExit(run())
