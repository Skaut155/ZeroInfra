#!/usr/bin/env python3
"""Configuración explícita de una T-Beam para demos ZeroInfra.

Dry-run por defecto. No usa Bluetooth ni toca el firmware fuente.
"""
import argparse
import shlex
import shutil
import subprocess
import sys
import time


def commands(a):
    p = [a.cli, '--port', a.port]
    result = [p + ['--set', 'telemetry.device_telemetry_enabled', 'true',
                    '--set', 'telemetry.device_update_interval', str(a.telemetry_seconds)]]
    # En la arquitectura actual la app Flutter publica en MQTT, no el ESP32.
    result.append(p + ['--set', 'mqtt.enabled', 'false'])
    result.append(p + ['--set', 'network.wifi_enabled', 'false'])
    if a.fixed_position:
        result.append(p + ['--set', 'position.fixed_position', 'true',
                           '--setlat', str(a.lat), '--setlon', str(a.lon),
                           '--setalt', str(a.alt)])
    if a.restore_gps:
        result.append(p + ['--set', 'position.fixed_position', 'false'])
    if a.position_precision is not None:
        result.append(p + ['--ch-set', 'module_settings.position_precision', str(a.position_precision),
                           '--ch-index', str(a.channel_index)])
    if a.include_altitude:
        result.append(p + ['--pos-fields', 'ALTITUDE', 'ALTITUDE_MSL'])
    return result


def main(argv=None):
    pa = argparse.ArgumentParser(description=__doc__)
    pa.add_argument('--port', required=True, help='Puerto USB, p. ej. /dev/ttyACM0')
    pa.add_argument('--cli', default='meshtastic', help='Ruta a CLI Meshtastic si no está en PATH')
    pa.add_argument('--telemetry-seconds', type=int, default=300)
    pa.add_argument('--fixed-position', action='store_true', help='Fijar coordenadas para pruebas ESTÁTICAS')
    pa.add_argument('--restore-gps', action='store_true', help='Desactivar posición fija para pruebas en movimiento')
    pa.add_argument('--lat', type=float)
    pa.add_argument('--lon', type=float)
    pa.add_argument('--alt', type=int)
    pa.add_argument('--position-precision', type=int, default=32, help='32 = posición exacta en canal compartido')
    pa.add_argument('--channel-index', type=int, default=0)
    pa.add_argument('--include-altitude', action='store_true', help='Configura solo ALTITUDE/ALTITUDE_MSL: revisar otros flags')
    pa.add_argument('--pause', type=float, default=6, help='Segundos entre comandos si la placa reinicia')
    pa.add_argument('--apply', action='store_true', help='Ejecutar comandos (sin esto solo los muestra)')
    a = pa.parse_args(argv)
    if not a.port.startswith('/dev/'):
        pa.error('--port debe ser un dispositivo serie /dev/...')
    if a.fixed_position and a.restore_gps:
        pa.error('--fixed-position y --restore-gps no pueden combinarse')
    if a.fixed_position:
        if a.lat is None or a.lon is None or a.alt is None:
            pa.error('Para --fixed-position se necesitan --lat, --lon y --alt')
        if not (-90 <= a.lat <= 90 and -180 <= a.lon <= 180):
            pa.error('Coordenadas fuera de rango')
    if not 60 <= a.telemetry_seconds <= 86400:
        pa.error('El intervalo de telemetría debe estar entre 60 y 86400 s')
    if a.position_precision is not None and not 0 <= a.position_precision <= 32:
        pa.error('La precisión debe estar entre 0 y 32')
    if not 0 <= a.channel_index <= 7:
        pa.error('Índice de canal fuera de rango')
    if a.pause < 0:
        pa.error('La pausa no puede ser negativa')
    all_commands = commands(a)
    print('CONFIGURACIÓN PLANEADA, puerto:', a.port)
    if a.position_precision == 32:
        print('AVISO: precisión 32 = ubicación exacta. Úsala solo en canales de prueba controlados.')
    if a.fixed_position:
        print('AVISO: la posición queda fija; no la uses para localizar a alguien en movimiento.')
    for i, cmd in enumerate(all_commands, 1):
        print(f'{i}.', shlex.join(cmd))
    if not a.apply:
        print('DRY-RUN: nada se ha escrito. Añade --apply después de revisar los comandos.')
        return 0
    if shutil.which(a.cli) is None:
        print('ERROR: no encuentro la CLI Meshtastic seleccionada.', file=sys.stderr)
        return 2
    for i, cmd in enumerate(all_commands, 1):
        print('Ejecutando', i, 'de', len(all_commands), flush=True)
        result = subprocess.run(cmd, check=False)
        if result.returncode:
            print('ERROR: comando fallido; detengo la configuración para evitar cambios parciales adicionales.', file=sys.stderr)
            return result.returncode
        if i < len(all_commands) and a.pause:
            time.sleep(a.pause)
    print('Comandos ejecutados. COMPRUEBA los valores con --get, el mapa y la app.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
