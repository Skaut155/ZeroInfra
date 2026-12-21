import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'apply_cristina_plan.py'


class PatchTests(unittest.TestCase):
    def test_dry_apply_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)/'ZeroInfra'
            (repo/'app').mkdir(parents=True)
            (repo/'hardware').mkdir()
            (repo/'README.md').write_text('sin tocar\n')
            cmd = [sys.executable, str(SCRIPT), str(repo)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((repo/'hardware'/'PLAN_CRISTINA_DEMO.md').exists())
            result = subprocess.run(cmd+['--apply'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((repo/'README.md').read_text(), 'sin tocar\n')
            self.assertTrue((repo/'hardware/tools/saturacion_controlada.py').exists())
            result = subprocess.run(cmd+['--apply'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('YA INSTALADO', result.stdout)
            with (repo/'hardware/tools/saturacion_controlada.py').open('a') as f:
                f.write('# local\n')
            result = subprocess.run(cmd+['--apply'], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)

    def test_wrong_repo(self):
        with tempfile.TemporaryDirectory() as td:
            p = subprocess.run([sys.executable, str(SCRIPT), td], capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)


if __name__ == '__main__':
    unittest.main()
