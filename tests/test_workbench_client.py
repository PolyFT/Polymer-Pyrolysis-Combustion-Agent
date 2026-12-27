"""Client regression using synthetic fetch responses and a minimal DOM double."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(shutil.which('node'), 'Node.js is required for client regression')
class WorkbenchClient(unittest.TestCase):
    def test_history_error_and_recovery(self):
        subprocess.run(['node', str(ROOT/'tests/workbench_client.cjs')], cwd=ROOT, check=True)

    def test_cross_snapshot_provenance(self):
        subprocess.run(['node', str(ROOT/'tests/workbench_provenance.cjs')], cwd=ROOT, check=True)
