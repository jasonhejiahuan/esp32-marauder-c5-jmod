"""Exercise the actual firmware parser without radio hardware."""
from pathlib import Path
import subprocess
import tempfile
import unittest

class PassivePlanTests(unittest.TestCase):
    def test_firmware_receive_only_contract(self):
        source=Path(__file__).with_name('passive_plan_test.cpp')
        with tempfile.TemporaryDirectory() as directory:
            binary=Path(directory)/'passive-plan-test'
            subprocess.run(['c++','-std=c++17','-Wall','-Wextra','-pedantic',str(source),'-o',str(binary)],check=True)
            subprocess.run([str(binary)],check=True)

if __name__=='__main__':unittest.main()
