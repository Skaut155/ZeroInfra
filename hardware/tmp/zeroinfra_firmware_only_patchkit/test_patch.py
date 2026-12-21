import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).parent
SPEC=importlib.util.spec_from_file_location('zpatch', HERE/'apply_firmware_only.py')
patch=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(patch)


def fixture(root):
    p=root/'src/mesh/NodeDB.cpp'; p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text('#ifdef USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL\n#endif\n')
    p=root/'src/modules/PositionModule.cpp'; p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text('meshtastic_Config_PositionConfig_PositionFlags_ALTITUDE_MSL\n')
    p=root/'src/modules/optional/Emergency/EmergencyWire.h'; p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text('#pragma once\n')
    (root/'userPrefs.jsonc').write_text('''{\n // "USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL": "900", // Device telemetry update interval in seconds\n}\n''')


def main():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)/'firmware';root.mkdir();fixture(root)
        cmd=[sys.executable,str(HERE/'apply_firmware_only.py'),str(root)]
        data=(root/'userPrefs.jsonc').read_bytes()
        assert subprocess.run(cmd, capture_output=True,text=True).returncode==0
        assert (root/'userPrefs.jsonc').read_bytes()==data, 'Dry-run unexpectedly wrote prefs'
        assert not (root/'tools').exists(), 'Dry-run unexpectedly created tools'
        p=subprocess.run(cmd+['--apply'],capture_output=True,text=True)
        assert p.returncode==0,p.stderr
        assert '"300"' in (root/'userPrefs.jsonc').read_text()
        assert (root/'tools/zeroinfra_configurar_tbeam.py').is_file()
        assert (root/'docs/ZEROINFRA_FIRMWARE_MQTT_GPS.md').is_file()
        p=subprocess.run(cmd+['--apply'],capture_output=True,text=True)
        assert p.returncode==0 and 'YA APLICADO' in p.stdout, (p.stdout,p.stderr)
        p=subprocess.run([sys.executable,str(root/'tools/zeroinfra_configurar_tbeam.py'),'--port','/dev/ttyACM0'],capture_output=True,text=True)
        assert p.returncode==0 and 'DRY-RUN' in p.stdout,p.stderr
        assert '--set telemetry.device_update_interval 300' in p.stdout
        assert '--pos-fields' not in p.stdout
        # Must stop on conflicting custom setting
        (root/'userPrefs.jsonc').write_text('"USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL": "600",\n')
        p=subprocess.run(cmd+['--apply'],capture_output=True,text=True)
        assert p.returncode!=0 and 'ACTIVO' in p.stderr,p.stderr
        # Must reject passing ZeroInfra root
        (Path(d)/'app').mkdir();(Path(d)/'app/pubspec.yaml').write_text('')
        p=subprocess.run([sys.executable,str(HERE/'apply_firmware_only.py'),str(d)],capture_output=True,text=True)
        assert p.returncode!=0 and 'raíz de ZeroInfra' in p.stderr,p.stderr
    print('OK: dry-run, aplicación, idempotencia, conflicto, herramienta y rutas')

if __name__=='__main__':main()
