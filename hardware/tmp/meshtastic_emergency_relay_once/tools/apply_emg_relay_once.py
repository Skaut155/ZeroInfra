#!/usr/bin/env python3
"""Parche incremental ZeroInfra: conservar el primer relay SOS y adelantar SOS firmados.

Se aplica a Meshtastic 2.8.2 b48e1e0 CON los parches EMG1 y per-hop previos.
Por defecto hace comprobación; --apply escribe. Nunca fuerza ACK/LoRa, no altera EMG1.
"""
from __future__ import annotations

import argparse
import difflib
from pathlib import Path
import shutil
import subprocess
import sys

MARKER = "EMG_RELAY_ONCE_V1"
FLAG_KEEP = "EMERGENCY_SOS_RELAY_ONCE"
FLAG_EARLY = "EMERGENCY_SOS_RELAY_EARLY"

FLOOD_INC = '#include "FloodingRouter.h"'
FLOOD_START = '''void FloodingRouter::perhapsCancelDupe(const meshtastic_MeshPacket *p)
{
'''
FLOOD_REPLACEMENT = '''void FloodingRouter::perhapsCancelDupe(const meshtastic_MeshPacket *p)
{
#if EMERGENCY_SOS_RELAY_ONCE
    // EMG_RELAY_ONCE_V1: keep the FIRST queued copy of a valid EMG1 ALERT.
    // FloodingRouter::shouldFilterReceived() still discards this duplicate;
    // no extra TX is queued. This deliberately trades extra airtime for coverage.
    // An unsigned alert may use this exception, but NEVER gains ALERT=110 here.
    if (p->transport_mechanism == meshtastic_MeshPacket_TransportMechanism_TRANSPORT_LORA &&
        isBroadcast(p->to) && EmergencyRelayPriority::eligible(*p, false) &&
        findInTxQueue(p->from, p->id)) {
        LOG_INFO("EMG_RELAY_KEEP,from=%08x,mesh_id=%08x,relay=%02x", p->from, p->id, p->relay_node);
        return;
    }
#endif
'''
RADIO_ANCHOR = '''    if (config.device.role == meshtastic_Config_DeviceConfig_Role_ROUTER) {
        return true;
    }

    return false;
'''
RADIO_REPLACEMENT = '''    if (config.device.role == meshtastic_Config_DeviceConfig_Role_ROUTER) {
        return true;
    }
#if EMERGENCY_SOS_RELAY_EARLY
    // EMG_RELAY_ONCE_V1: the previous per-hop policy assigned ALERT=110 only
    // after the EMG1 origin check and verified XEdDSA signature. The payload
    // is already encrypted here: use LOCAL priority metadata, not portNum.
    // Never accelerate our own packets or any non-broadcast transmission.
    if (p && !isFromUs(p) && isBroadcast(p->to) &&
        p->priority == meshtastic_MeshPacket_Priority_ALERT) {
        LOG_INFO("EMG_RELAY_EARLY,from=%08x,mesh_id=%08x,priority=%u", p->from, p->id,
                 (unsigned)p->priority);
        return true;
    }
#endif

    return false;
'''


def replace_once(text: str, old: str, new: str, label: str) -> str:
    found = text.count(old)
    if found != 1:
        raise ValueError(f"{label}: esperaba 1 anclaje; encontrados {found}. No se ha modificado nada.")
    return text.replace(old, new, 1)


def patch_flood(s: str) -> str:
    if MARKER in s:
        raise ValueError('FloodingRouter.cpp: el parche ya está aplicado')
    s = replace_once(s, FLOOD_INC,
        '''#include "FloodingRouter.h"
#if EMERGENCY_SOS_RELAY_ONCE
#include "modules/optional/Emergency/EmergencyRelayPriority.h"
#endif''',
        'FloodingRouter.cpp include')
    s = replace_once(s, FLOOD_START, FLOOD_REPLACEMENT,
                     'FloodingRouter.cpp perhapsCancelDupe')
    return s


def patch_radio(s: str) -> str:
    if MARKER in s:
        raise ValueError('RadioInterface.cpp: el parche ya está aplicado')
    return replace_once(s, RADIO_ANCHOR, RADIO_REPLACEMENT,
                        'RadioInterface.cpp shouldRebroadcastEarlyLikeRouter')


def patch_ini(s: str) -> str:
    if f'-D{FLAG_KEEP}=1' in s or f'-D{FLAG_EARLY}=1' in s:
        raise ValueError('platformio.ini: los flags del parche ya existen')
    # Require the existing per-hop flag in exactly the two experimental envs.
    anchor = '  -DEMERGENCY_PER_HOP_PRIORITY=1'
    if s.count(anchor) != 2:
        raise ValueError('platformio.ini: esperaba 2 flags EMERGENCY_PER_HOP_PRIORITY=1. Revisa los parches anteriores.')
    return s.replace(anchor, anchor +
                     '\n  -DEMERGENCY_SOS_RELAY_ONCE=1'
                     '\n  -DEMERGENCY_SOS_RELAY_EARLY=1')


def git_run(root: Path, *args: str) -> str:
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def prepare(root: Path) -> dict[Path, str]:
    files = {
        Path('src/mesh/FloodingRouter.cpp'): patch_flood,
        Path('src/mesh/RadioInterface.cpp'): patch_radio,
        Path('platformio.ini'): patch_ini,
    }
    required = [
        'src/modules/optional/Emergency/EmergencyWire.h',
        'src/modules/optional/Emergency/EmergencyRelayPriority.h',
        'src/mesh/NextHopRouter.cpp',
        'platformio.ini',
    ]
    for rel in required:
        if not (root / rel).is_file():
            raise ValueError(f'Falta archivo de los parches previos: {rel}')
    if 'promoteRelay(' not in (root / 'src/mesh/NextHopRouter.cpp').read_text(encoding='utf-8'):
        raise ValueError('Falta la promoción por salto en NextHopRouter.cpp')

    current = {r: (root / r).read_text(encoding='utf-8') for r in files}
    installed = MARKER in current[Path('src/mesh/FloodingRouter.cpp')]
    if installed:
        if (MARKER in current[Path('src/mesh/RadioInterface.cpp')] and \
           current[Path('platformio.ini')].count(f'-D{FLAG_KEEP}=1') == 2 and \
           current[Path('platformio.ini')].count(f'-D{FLAG_EARLY}=1') == 2):
            return {}
        raise ValueError('El parche está aplicado parcialmente. No sobrescribo archivos.')
    if MARKER in current[Path('src/mesh/RadioInterface.cpp')] or f'-D{FLAG_KEEP}=1' in current[Path('platformio.ini')]:
        raise ValueError('El parche parece parcialmente aplicado. Revisa antes de continuar.')
    return {root / rel: patch(current[rel]) for rel, patch in files.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('firmware', type=Path, help='Raíz del submódulo de firmware (no raíz de ZeroInfra)')
    ap.add_argument('--show-diff', action='store_true', help='Mostrar diferencias; no aplica')
    ap.add_argument('--apply', action='store_true', help='Aplicar después de verificar')
    ap.add_argument('--allow-dirty', action='store_true', help='Admitir cambios locales sin commit (no recomendado)')
    args = ap.parse_args()
    root = args.firmware.expanduser().resolve()
    try:
        if git_run(root, 'rev-parse', '--show-toplevel') != str(root):
            raise ValueError('La ruta indicada no es la raíz Git del firmware.')
        changes = prepare(root)
        if not changes:
            print('YA APLICADO. No se realizan cambios.')
            return 0
        status = git_run(root, 'status', '--porcelain')
        if status and args.apply and not args.allow_dirty:
            raise ValueError('Hay archivos sin commit; haz commit antes o usa --allow-dirty.')
        for path, new in changes.items():
            rel = path.relative_to(root)
            print('MODIFICAR:', rel)
            if args.show_diff:
                previous = path.read_text(encoding='utf-8')
                sys.stdout.writelines(difflib.unified_diff(
                    previous.splitlines(True), new.splitlines(True),
                    fromfile=str(rel), tofile=str(rel) + ' (propuesta)'))
        if not args.apply:
            print('COMPROBACIÓN OK (dry-run). Usa --apply para escribir.')
            return 0
        backup_root = root / '.emg_relay_once_backups'
        for path in changes:
            if (backup_root / path.relative_to(root)).exists():
                raise ValueError('Ya existe una copia de seguridad previa; no se sobrescribe.')
        for path in changes:
            backup = backup_root / path.relative_to(root)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
        for path, new in changes.items():
            path.write_text(new, encoding='utf-8')
        print('APLICADO. Backups:', backup_root)
        print('Ahora: git diff --check && pio run -e tbeam-emergency')
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
