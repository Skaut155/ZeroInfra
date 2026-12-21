import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/apply_emg_relay_once.py'
spec = importlib.util.spec_from_file_location('emg_relay_patch', SCRIPT)
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)

class Tests(unittest.TestCase):
    def test_flood(self):
        original = '''#include "FloodingRouter.h"
other code
void FloodingRouter::perhapsCancelDupe(const meshtastic_MeshPacket *p)
{
    if (p->transport_mechanism == meshtastic_MeshPacket_TransportMechanism_TRANSPORT_LORA && roleAllowsCancelingDupe(p)) {
        if (Router::cancelSending(p->from, p->id))
            txRelayCanceled++;
    }
}'''
        out = patch.patch_flood(original)
        self.assertIn('EMG_RELAY_KEEP', out)
        self.assertIn('EmergencyRelayPriority::eligible(*p, false)', out)
        self.assertIn('findInTxQueue(p->from, p->id)', out)
        self.assertIn('Router::cancelSending(p->from, p->id)', out)
        with self.assertRaises(ValueError):patch.patch_flood(out)

    def test_radio(self):
        src = 'xxx\n' + patch.RADIO_ANCHOR + '\n'
        out = patch.patch_radio(src)
        self.assertIn('EMG_RELAY_EARLY', out)
        self.assertIn('meshtastic_MeshPacket_Priority_ALERT', out)
        with self.assertRaises(ValueError):patch.patch_radio(out)

    def test_ini(self):
        ini = '[env:tbeam-emergency]\n  -DEMERGENCY_PER_HOP_PRIORITY=1\n[env:tbeam-emergency-aging]\n  -DEMERGENCY_PER_HOP_PRIORITY=1\n'
        out = patch.patch_ini(ini)
        self.assertEqual(out.count('-DEMERGENCY_SOS_RELAY_ONCE=1'), 2)
        self.assertEqual(out.count('-DEMERGENCY_SOS_RELAY_EARLY=1'), 2)
        with self.assertRaises(ValueError):patch.patch_ini(out)

if __name__ == '__main__':unittest.main()
