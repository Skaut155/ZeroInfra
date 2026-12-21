import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/apply_emg_relay_once.py"
spec = importlib.util.spec_from_file_location("emg_patch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class Integration(unittest.TestCase):
    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "src/mesh").mkdir(parents=True)
            (root / "src/modules/optional/Emergency").mkdir(parents=True)
            (root / "src/mesh/FloodingRouter.cpp").write_text("""#include "FloodingRouter.h"
void FloodingRouter::perhapsCancelDupe(const meshtastic_MeshPacket *p)
{
    if (p->transport_mechanism == meshtastic_MeshPacket_TransportMechanism_TRANSPORT_LORA && roleAllowsCancelingDupe(p)) {
        if (Router::cancelSending(p->from, p->id)) txRelayCanceled++;
    }
}
""")
            (root / "src/mesh/RadioInterface.cpp").write_text("void f() {\n"+mod.RADIO_ANCHOR+"}\n")
            (root / "src/mesh/NextHopRouter.cpp").write_text("promoteRelay(foo);\n")
            for name in ("EmergencyWire.h", "EmergencyRelayPriority.h"):
                (root / "src/modules/optional/Emergency" / name).write_text("// present\n")
            (root / "platformio.ini").write_text("[env:tbeam-emergency]\n  -DEMERGENCY_PER_HOP_PRIORITY=1\n[env:tbeam-emergency-aging]\n  -DEMERGENCY_PER_HOP_PRIORITY=1\n")
            subprocess.run(["git","init","-q",str(root)],check=True)
            subprocess.run(["git","-C",str(root),"add","."],check=True)
            subprocess.run(["git","-C",str(root),"-c","user.email=test@example.test","-c","user.name=Test","commit","-qm","base"],check=True)
            def call(*args):
                return subprocess.run([sys.executable,str(SCRIPT),str(root),*args],text=True,capture_output=True)
            r=call("--show-diff")
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertIn("COMPROBACIÓN OK",r.stdout)
            self.assertNotIn(mod.MARKER,(root / "src/mesh/FloodingRouter.cpp").read_text())
            r=call("--apply")
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertIn("EMG_RELAY_KEEP",(root / "src/mesh/FloodingRouter.cpp").read_text())
            self.assertIn("EMG_RELAY_EARLY",(root / "src/mesh/RadioInterface.cpp").read_text())
            self.assertTrue((root / ".emg_relay_once_backups/src/mesh/FloodingRouter.cpp").exists())
            self.assertEqual(call("--apply").returncode,0)

if __name__=="__main__":unittest.main()
