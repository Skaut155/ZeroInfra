#!/usr/bin/env python3
"""No-device smoke tests for the incremental patch applicator."""
import tempfile
from pathlib import Path
from apply_patch import patch, main, APP_CLIENT, APP_PUBSPEC, APP_MANIFEST, APP_TEST, APP_RESOLVER, FW_ROUTER, FW_WIRE, FW_GPS


def fixture(root: Path):
    paths = {
        APP_CLIENT: """import 'emergency_policy.dart';
class MeshtasticClient {
  Future<void> sendSos() async {
    final me = 1;
    final self = _nodes[me];
    final fix = (self != null && self.hasPosition) ? self : null;
    final text = EmergencyText.encode(latitude: fix?.latitude, longitude: fix?.longitude);
    final ownAlert = EmergencyAlert(latitude: fix?.latitude, longitude: fix?.longitude);
  }
}
""",
        APP_PUBSPEC: 'name: zero_infra\nenvironment:\n  sdk: ">=3.5.0 <4.0.0"\ndependencies:\n  flutter:\n    sdk: flutter\n',
        APP_MANIFEST: '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n<application/>\n</manifest>\n',
        FW_ROUTER: '#include "Router.h"\nErrorCode Router::sendLocal(meshtastic_MeshPacket *p, RxSource src)\n{\n    if (p->to == 0) {}\n}\n',
        FW_WIRE: 'static constexpr size_t HEADER_SIZE = 20;\nstatic constexpr size_t MAX_TEXT_SIZE = 160;\nenum class Kind : uint8_t { Alert = 1 };\n'
    }
    for rel, content in paths.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf8')


def test():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        fixture(root)
        plan = patch(root, False)
        assert APP_CLIENT in {p.relative_to(root) for p in plan}
        assert FW_ROUTER not in {p.relative_to(root) for p in plan}
        for p,(old,new) in plan.items(): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(new,encoding='utf8')
        assert not patch(root, False), 'not idempotent on Flutter changes'
        assert (root / APP_TEST).read_text().count('package:zero_infra/') == 2
        assert (root / APP_PUBSPEC).read_text().count('geolocator:') == 1
        assert (root / APP_MANIFEST).read_text().count('ACCESS_FINE_LOCATION') == 1
        fwplan = patch(root, True)
        assert FW_ROUTER in {p.relative_to(root) for p in fwplan}
        assert FW_GPS in {p.relative_to(root) for p in fwplan}
        for p,(_,new) in fwplan.items(): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(new,encoding='utf8')
        assert not patch(root,True), 'not idempotent on firmware changes'
        # Fail safely when the expected app source is not recognized.
        t = root / APP_CLIENT
        t.write_text(t.read_text().replace('resolveSosPosition(self)', 'resolveSosPositionOther(self)'))
        try: patch(root,False)
        except ValueError: pass
        else: raise AssertionError('Did not refuse partial patch')
    print('OK: app, Android permissions, firmware optional, idempotencia, conflicto y pruebas')

if __name__ == '__main__': test()
