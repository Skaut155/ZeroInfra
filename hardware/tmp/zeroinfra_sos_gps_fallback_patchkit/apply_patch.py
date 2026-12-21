#!/usr/bin/env python3
"""ZeroInfra SOS GPS fallback: app feature, optional firmware TX diagnostics.

Dry-run by default, --apply to write, --firmware-trace to add optional logs.
Only edits recognized anchor points. No firmware changes are required for
phone GPS fallback; Flutter must include the phone location in the EMG1 text.
"""
from __future__ import annotations

import argparse
import difflib
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
APP_CLIENT = Path('app/lib/data/meshtastic/meshtastic_client.dart')
APP_RESOLVER = Path('app/lib/data/location/sos_position_resolver.dart')
APP_TEST = Path('app/test/data/sos_position_resolver_test.dart')
APP_PUBSPEC = Path('app/pubspec.yaml')
APP_MANIFEST = Path('app/android/app/src/main/AndroidManifest.xml')
APP_PLIST = Path('app/ios/Runner/Info.plist')
FW_ROUTER = Path('hardware/firmware-emergency/src/mesh/Router.cpp')
FW_WIRE = Path('hardware/firmware-emergency/src/modules/optional/Emergency/EmergencyWire.h')
FW_GPS = Path('hardware/firmware-emergency/src/modules/optional/Emergency/EmergencyGpsText.h')

IMPORT_ANCHOR = "import 'emergency_policy.dart';\n"
IMPORT_EXTRA = "import '../location/sos_position_resolver.dart';\n"
SOS_ANCHOR = '    final fix = (self != null && self.hasPosition) ? self : null;\n'
SOS_EXTRA = ("    // SOS GPS: board first; the phone supplies the fallback through BLE.\n"
             "    final fix = await resolveSosPosition(self);\n"
             "    debugPrint('EMG_SOS_GPS_SOURCE,source=${fix?.source.name ?? \"none\"}');\n")
FW_INCLUDE_ANCHOR = '#include "Router.h"\n'
FW_INCLUDE_EXTRA = ("#if defined(EMERGENCY_ENABLE_MODULE) && EMERGENCY_ENABLE_MODULE\n"
                    "#include \"modules/optional/Emergency/EmergencyWire.h\"\n"
                    "#include \"modules/optional/Emergency/EmergencyGpsText.h\"\n"
                    "#endif\n")
FW_FUNC_ANCHOR = 'ErrorCode Router::sendLocal(meshtastic_MeshPacket *p, RxSource src)\n{\n'
FW_TRACE = '''#if defined(EMERGENCY_ENABLE_MODULE) && EMERGENCY_ENABLE_MODULE
    // TX-only diagnostic: never modifies the EMG1 payload or routing priority.
    // The location source (T-Beam/phone) is chosen by Flutter; the existing
    // @lat,lon SOS text does not carry a source identifier on the radio.
    if (src == RX_SRC_USER && p->which_payload_variant == meshtastic_MeshPacket_decoded_tag &&
        p->decoded.portnum == meshtastic_PortNum_PRIVATE_APP) {
        EmergencyWire::Message emg = {};
        if (EmergencyWire::parse(p->decoded.payload.bytes, p->decoded.payload.size, emg) &&
            emg.kind == EmergencyWire::Kind::Alert) {
            EmergencyGpsText::Position coordinates = {};
            if (EmergencyGpsText::parse(emg.text, emg.textSize, coordinates)) {
                LOG_INFO("EMG_SOS_TX_GPS,origin=%08x,id=%08x,lat_e5=%d,lon_e5=%d",
                         emg.originNode, emg.id, int(coordinates.latitudeE5), int(coordinates.longitudeE5));
            } else {
                LOG_INFO("EMG_SOS_TX_GPS,origin=%08x,id=%08x,no_gps=1", emg.originNode, emg.id);
            }
        }
    }
#endif
'''


def replace_once(src: str, old: str, new: str, label: str) -> str:
    count = src.count(old)
    if count != 1:
        raise ValueError(f'{label}: esperaba un anclaje, encontrados {count}; no modifico el repositorio')
    return src.replace(old, new, 1)


def stage(plan, path: Path, new: str):
    if path.exists():
        old = path.read_text(encoding='utf-8')
        if old == new:
            return
    else:
        old = None
    plan[path] = (old, new)


def stage_new(plan, path: Path, bundle_name: str):
    contents = (PACKAGE / bundle_name).read_text(encoding='utf-8')
    if path.is_file() and path.read_text(encoding='utf-8') != contents:
        raise ValueError(f'{path}: ya existe y es diferente; no sobrescribo')
    stage(plan, path, contents)


def patch(root: Path, firmware_trace: bool):
    if not (root / APP_PUBSPEC).is_file() or not (root / APP_CLIENT).is_file():
        raise ValueError(f'No parece raíz de ZeroInfra: {root}')
    plan = {}
    target = root / APP_CLIENT
    src = target.read_text(encoding='utf-8')
    if 'resolveSosPosition(self)' in src:
        if IMPORT_EXTRA not in src or SOS_EXTRA not in src:
            raise ValueError('El cliente parece parcialmente modificado; revisar manualmente')
    else:
        src = replace_once(src, IMPORT_ANCHOR, IMPORT_ANCHOR + IMPORT_EXTRA, str(APP_CLIENT))
        src = replace_once(src, SOS_ANCHOR, SOS_EXTRA, str(APP_CLIENT))
    # Ensure both local and sent alert get selected lat/lon (not stale self values).
    if src.count('latitude: fix?.latitude') < 2 or src.count('longitude: fix?.longitude') < 2:
        raise ValueError('La estructura sendSos() ya no coincide: faltan usos de fix en el SOS')
    stage(plan, target, src)
    stage_new(plan, root / APP_RESOLVER, 'sos_position_resolver.dart')

    pubspec = root / APP_PUBSPEC
    yaml = pubspec.read_text(encoding='utf-8')
    if not re.search(r'^\s*geolocator\s*:', yaml, re.M):
        yaml = replace_once(yaml, 'dependencies:\n', 'dependencies:\n  geolocator: ^14.1.2\n', str(APP_PUBSPEC))
    stage(plan, pubspec, yaml)

    manifest = root / APP_MANIFEST
    if not manifest.is_file():
        raise ValueError(f'No existe {manifest}')
    xml = manifest.read_text(encoding='utf-8')
    wanted = ['android.permission.ACCESS_COARSE_LOCATION', 'android.permission.ACCESS_FINE_LOCATION']
    missing = [v for v in wanted if v not in xml]
    if missing:
        opening = re.search(r'<manifest\b[^>]*>', xml, re.S)
        if not opening:
            raise ValueError('AndroidManifest.xml: no encuentro etiqueta manifest')
        lines = ''.join(f'\n    <uses-permission android:name="{n}" />' for n in missing)
        xml = xml[:opening.end()] + lines + xml[opening.end():]
    stage(plan, manifest, xml)

    plist = root / APP_PLIST
    if plist.is_file():
        txt = plist.read_text(encoding='utf-8')
        if 'NSLocationWhenInUseUsageDescription' not in txt:
            opening = re.search(r'<dict>', txt)
            if not opening:
                raise ValueError('Info.plist: no encuentro <dict>')
            insert = ('\n\t<key>NSLocationWhenInUseUsageDescription</key>\n'
                      '\t<string>ZeroInfra necesita la ubicacion del movil para incluirla en un SOS cuando la placa no tiene GPS.</string>')
            txt = txt[:opening.end()] + insert + txt[opening.end():]
        stage(plan, plist, txt)

    # Tests do not depend on the app's package name: adapt its import to pubspec.
    test_text = (PACKAGE / 'sos_position_resolver_test.dart').read_text(encoding='utf-8')
    match = re.search(r'^name:\s*([\w-]+)', yaml, re.M)
    if not match:
        raise ValueError('pubspec.yaml: no encuentro name:')
    test_text = test_text.replace('package:zeroinfra/', f'package:{match.group(1)}/')
    test_text = test_text.replace("import 'package:geolocator/geolocator.dart' show LocationPermission;\n", '')
    test_path = root / APP_TEST
    if test_path.is_file() and test_path.read_text(encoding='utf-8') != test_text:
        raise ValueError(f'{APP_TEST}: ya existe y no coincide; no sobrescribo')
    stage(plan, test_path, test_text)

    if firmware_trace:
        fw_router = root / FW_ROUTER
        fw_wire = root / FW_WIRE
        if not fw_router.is_file() or not fw_wire.is_file():
            raise ValueError('Faltan Router.cpp / EmergencyWire.h: firmware opcional no disponible')
        wire = fw_wire.read_text(encoding='utf-8')
        if not all(token in wire for token in ('HEADER_SIZE = 20', 'MAX_TEXT_SIZE = 160', 'enum class Kind', 'Alert = 1')):
            raise ValueError('Firmware EMG1 v1 no reconocido; no modificar')
        fw = fw_router.read_text(encoding='utf-8')
        if 'EMG_SOS_TX_GPS,' in fw:
            if FW_TRACE not in fw or FW_INCLUDE_EXTRA not in fw:
                raise ValueError('Firmware trace parcialmente instalado; revisar manualmente')
        else:
            fw = replace_once(fw, FW_INCLUDE_ANCHOR,
                              FW_INCLUDE_ANCHOR + FW_INCLUDE_EXTRA, str(FW_ROUTER))
            fw = replace_once(fw, FW_FUNC_ANCHOR,
                              FW_FUNC_ANCHOR + FW_TRACE, str(FW_ROUTER))
        stage(plan, fw_router, fw)
        gps_header = root / FW_GPS
        if gps_header.is_file():
            if 'namespace EmergencyGpsText' not in gps_header.read_text(encoding='utf-8'):
                raise ValueError('EmergencyGpsText.h desconocido')
        else:
            stage_new(plan, gps_header, 'EmergencyGpsText.h')
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repository', type=Path, help='Raíz de ZeroInfra que contiene app/ y hardware/')
    parser.add_argument('--apply', action='store_true', help='Escribir cambios (por defecto dry-run)')
    parser.add_argument('--show-diff', action='store_true', help='Mostrar diffs (sin cambios)')
    parser.add_argument('--firmware-trace', action='store_true', help='Añadir logs EMG_SOS_TX_GPS opcionales al firmware')
    args = parser.parse_args()
    root = args.repository.expanduser().resolve()
    try:
        changes = patch(root, args.firmware_trace)
    except (ValueError, OSError, UnicodeError) as exc:
        parser.error(str(exc))
    if not changes:
        print('YA APLICADO: no se necesitan cambios')
        return 0
    for path, (old, new) in changes.items():
        rel = path.relative_to(root)
        print(f'ARCHIVO: {rel}')
        if old is None:
            print('  + archivo nuevo')
        if not args.apply or args.show_diff:
            print(''.join(difflib.unified_diff((old or '').splitlines(True), new.splitlines(True),
                                               fromfile=f'a/{rel}', tofile=f'b/{rel}')))
    if not args.apply:
        print('DRY-RUN OK. No se ha modificado el repositorio.')
        return 0
    backup_root = root / '.zeroinfra_sos_gps_backups' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup_root.mkdir(parents=True, exist_ok=True)
    # Copy original files BEFORE modifying anything. Abort on any error.
    for path, (old, _) in changes.items():
        if old is not None:
            dest = backup_root / path.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    written = []
    try:
        for path, (_, new) in changes.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(new, encoding='utf-8')
            written.append(path)
    except Exception:
        # Restore changed files if a write fails halfway through.
        for path in reversed(written):
            before, _ = changes[path]
            if before is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(before, encoding='utf-8')
        raise
    print(f'APLICADO. Backup: {backup_root}')
    print('Ahora ejecutar: cd app && flutter pub get && dart format ... && flutter test && flutter analyze')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
