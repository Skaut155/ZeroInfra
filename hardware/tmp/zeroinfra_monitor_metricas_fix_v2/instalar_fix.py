#!/usr/bin/env python3
"""Actualiza únicamente zeroinfra_escuchar_metricas.py, con dry-run y copia de seguridad."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import difflib
import shutil
import sys

SOURCE = Path(__file__).with_name('zeroinfra_escuchar_metricas.py')
OLD_MARKERS = (
    'def format_telemetry(telemetry):',
    "'num_tx_dropped': s.num_tx_dropped,",
    'Handshake Protobuf OK (config_complete_id).',
)
NEW_MARKER = "Compatibilidad: ignora los campos de LocalStats ausentes"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path, help='Ruta al monitor antiguo en tu proyecto')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Sustituye el monitor tras hacer backup')
    mode.add_argument('--show-diff', action='store_true', help='Muestra cambios sin modificar nada')
    args = parser.parse_args(argv)

    target = args.target.expanduser().resolve()
    try:
        before = target.read_text(encoding='utf-8')
        after = SOURCE.read_text(encoding='utf-8')
    except OSError as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2

    if before == after:
        print('YA ACTUALIZADO. No se modifican archivos.')
        return 0
    if NEW_MARKER in before:
        print('ERROR: parece ser otra versión corregida. No voy a sobrescribirla.', file=sys.stderr)
        return 2
    if not all(marker in before for marker in OLD_MARKERS):
        print('ERROR: el archivo no coincide con el monitor antiguo del patchkit. '
              'No se sobrescribe.', file=sys.stderr)
        return 2

    print('Destino:', target)
    if args.show_diff or not args.apply:
        print(''.join(difflib.unified_diff(before.splitlines(keepends=True),
              after.splitlines(keepends=True), fromfile='monitor antiguo', tofile='monitor corregido')))
        print('DRY-RUN: no se ha escrito ningún archivo.')
        return 0
    backup = target.with_name(target.name + '.bak.' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    if backup.exists():
        print(f'ERROR: backup ya existe: {backup}', file=sys.stderr)
        return 2
    try:
        shutil.copy2(target, backup)
        target.write_text(after, encoding='utf-8')
    except OSError as exc:
        print(f'ERROR de escritura: {exc}', file=sys.stderr)
        if backup.exists():
            shutil.copy2(backup, target)
        return 3
    print('CORREGIDO:', target)
    print('Backup:', backup)
    print('No se han modificado el firmware, la placa ni Flutter.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
