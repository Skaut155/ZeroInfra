#!/usr/bin/env python3
"""ZeroInfra · parche SOLO para el firmware Meshtastic ya personalizado.

Dry-run por defecto. No edita Flutter, protos de ZeroInfra, backend ni el broker.
El instalador es AUTOCONTENIDO: no necesita carpeta overlay.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import difflib
import re
import shutil
import sys
import zlib
from pathlib import Path

EMBEDDED = {'tools/zeroinfra_configurar_tbeam.py': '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', 'docs/ZEROINFRA_FIRMWARE_MQTT_GPS.md': 'eNpdVMtuIzcQvPsrGsglEWxpH0gONnJYZ+2FA9lWYgUBcjFbnJZML4ecJTnaOH/jYw4+BPsJ+rFUc0Z2NpcZkMPpquoq9jf0U2y7FFdsXQySqRFau9R+5iTH9GFxc0iLFEtc9Wt6oHb3d0nOcj44OKLJ5Hw8OJkc06Xku8K5OEsbCZIYx5NYtxJqJWS+R23zngubmdGzC7YfpRiyMbwggEjnopLwlPtVu/vS9D6S6cYDeWZQ1nMmiwcqXnGIi9MRscG+BDI52VkLiNmwXaSpy4HdzEzB/CoCuO2c58mEmDpOxSXVbv6QFC/COvGsggJxWrWiFSpzKB5BS/JsEbMraNtlXU9t15m9eLO4vrlYXlxf3b5bLAx9a96a774G8tGy31cAKeO5uNI3cutUJL6HzfM6C5Rtd08cKDuSXHaPgRqXuxjcClROyLAffq+HXbC+fxCyPYcm6g7b4rb43bybLy+Wv70/qyD7xe3lzVw35E+Xi1AfaMs+JtruHr1r4tCCs1y42T1pFznXZsxVw03hkg1tHd+z9r+Il1ZKAtsTOvd9KZKo6wWiYXbufeEECQyS65haBG/3JVAHtNP5GTjwJsmGk+e6t5VQOHCe0pkfFGvHtpFCHFtCP99cX9HlL8vlSPPyw2tlN8YOoYLwRk8TYgUiqSBSb77/wRyCQiOdhMYBRdQWj/R97d2UroYG7v5hHBjbDC9zr0ak3pYehq9c4OR4oHCa4keIVk7KBMjPsQKBlUcDlQvyvXV4SeNY8S/wSEHKiYobDEv0uzs6d2iLFtNK6Mvy6FS41TCxUmDi9Kl3RSqTgcF899RiR9HX7h5l3r56Rfl/9lSYLBvl//rNntk4CObx18GBu5hgpF66pHqdfZkU4AKv1L9D1ZOir28Lw7ymyRNwHtfOxiEAcCAjMWpunh4cLFQAMqEDBxQ/9bWiOjxk4jn1o3f7wTQUy7TqUS3Br/EWoSPDUNEpgEECiltnMYBwS0pMNfGLmEro2x/fmrGoj5uarSHwScB8ULZ3eohuECtAAZwdB2bKmpiMbyrZDxFChGf7cXZID1xFDSha9kXbHa9QHWAO1VxbYxqs69i3tdA4DXTcjYMADUMS73gDJwx26oSsk4f6rsGYo6OjJG0sGAE1GhkFE6T/BdLPI5b7Etvdo97hCnSsBpTEGiOI3krKlV/z334/1OVe4/5Oa2ZrDBBVKKk4kiG4VXf/BXQ9Sns='}

DEFAULT_KEY = 'USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL'
DEFAULT_VALUE = '300'


def patch_preferences(s: str) -> str:
    active = re.findall(r'^[ \t]*"'+DEFAULT_KEY+r'"[ \t]*:[ \t]*"([^"\r\n]+)"', s, re.M)
    if len(active) > 1:
        raise ValueError('userPrefs.jsonc: clave de telemetría activa duplicada.')
    if active:
        if active[0] == DEFAULT_VALUE:
            return s
        raise ValueError('userPrefs.jsonc: hay un valor ACTIVO de telemetría distinto de 300; no lo sobrescribo.')
    commented = re.compile(r'^([ \t]*)//[ \t]*"'+DEFAULT_KEY+r'"[ \t]*:[ \t]*"\d+"[ \t]*,[^\r\n]*$', re.M)
    matches = list(commented.finditer(s))
    if len(matches) != 1:
        raise ValueError('No encuentro la línea comentada de USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL (firmware distinto).')
    m = matches[0]
    new = m.group(1) + '"' + DEFAULT_KEY + '": "' + DEFAULT_VALUE + '", // ZeroInfra: valor de fábrica, SOLO en primer arranque/reset'
    return s[:m.start()] + new + s[m.end():]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('firmware', type=Path, help='RAÍZ del submódulo firmware-emergency, NO ZeroInfra')
    p.add_argument('--apply', action='store_true', help='Escribir cambios; sin ello solo comprueba')
    p.add_argument('--show-diff', action='store_true', help='Mostrar diff antes de aplicar')
    a = p.parse_args(argv)
    root = a.firmware.resolve()
    if (root/'app/pubspec.yaml').exists() or (root/'protos/meshtastic').exists():
        p.error('Has pasado la raíz de ZeroInfra; pasa hardware/firmware-emergency')
    required = [
        'userPrefs.jsonc', 'src/mesh/NodeDB.cpp',
        'src/modules/PositionModule.cpp',
        'src/modules/optional/Emergency/EmergencyWire.h',
    ]
    absent=[f for f in required if not (root/f).is_file()]
    if absent:
        p.error('No parece el firmware EMG1 esperado. Faltan: '+', '.join(absent))
    node=(root/'src/mesh/NodeDB.cpp').read_text(encoding='utf-8')
    position=(root/'src/modules/PositionModule.cpp').read_text(encoding='utf-8')
    if DEFAULT_KEY not in node or 'PositionFlags_ALTITUDE_MSL' not in position:
        p.error('No se han encontrado los puntos de soporte de telemetría/altitud de Meshtastic. Revisa versión.')
    proposed = {}
    pref=root/'userPrefs.jsonc'
    try:
        before=pref.read_text(encoding='utf-8')
        after=patch_preferences(before)
        if after!=before:
            proposed[pref]=after.encode('utf-8')
        for dest, zipdata in EMBEDDED.items():
            target=root/dest
            content=zlib.decompress(base64.b64decode(zipdata))
            if target.exists() and target.read_bytes()!=content:
                raise ValueError('Archivo existente con contenido distinto: '+dest+' (no lo sobrescribo).')
            if not target.exists():
                proposed[target]=content
    except (OSError,ValueError) as e:
        p.error(str(e))
    print('CAMBIOS SOLO EN FIRMWARE:')
    for path, data in proposed.items():
        print(' -',path.relative_to(root))
        if a.show_diff:
            old = path.read_text('utf-8').splitlines(keepends=True) if path.exists() else []
            new = data.decode('utf-8').splitlines(keepends=True)
            print(''.join(difflib.unified_diff(old,new,fromfile='antes/'+str(path.relative_to(root)),tofile='después/'+str(path.relative_to(root)))),end='')
    if not a.apply:
        print('COMPROBACIÓN OK. Dry-run: no se ha modificado nada. --apply para instalar.')
        return 0
    if not proposed:
        print('YA APLICADO. No hay cambios.')
        return 0
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backups=root/'.zeroinfra_firmware_backups'/stamp
    for path in proposed:
        if path.exists():
            backup=backups/path.relative_to(root)
            backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,backup)
    changed=[]
    try:
        for path, data in proposed.items():
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
            changed.append(path)
    except Exception:
        for path in reversed(changed):
            backup=backups/path.relative_to(root)
            if backup.exists():
                shutil.copy2(backup,path)
            else:
                path.unlink(missing_ok=True)
        raise
    print('APLICADO OK. Archivos modificados:',len(changed))
    if backups.exists():
        print('Copia de seguridad:',backups)
    print('Los 300 s de userPrefs son SOLO valor de fábrica; para las placas YA flasheadas:')
    print('python3 tools/zeroinfra_configurar_tbeam.py --port /dev/ttyACM0 --apply')
    print('No hagas git add . sin revisar .zeroinfra_firmware_backups/')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
