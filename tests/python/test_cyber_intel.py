import sys
import unittest
from pathlib import Path
APP_DIR = Path(__file__).resolve().parents[2] / "desktop" / "app"
sys.path.insert(0, str(APP_DIR))
from cyber_intel import ScopeError, _host_allowed, assess_target

class CyberScopeTests(unittest.TestCase):
    def test_exact_ip_scope(self):
        self.assertTrue(_host_allowed("192.168.1.10", ["192.168.1.10"]))
        self.assertFalse(_host_allowed("192.168.1.11", ["192.168.1.10"]))
    def test_cidr_scope(self):
        self.assertTrue(_host_allowed("10.0.0.9", ["10.0.0.0/24"]))
        self.assertFalse(_host_allowed("10.0.1.9", ["10.0.0.0/24"]))
    def test_exact_hostname_scope(self):
        self.assertTrue(_host_allowed("lab.example.test", ["lab.example.test"]))
        self.assertFalse(_host_allowed("other.example.test", ["lab.example.test"]))
    def test_out_of_scope_rejected_before_network(self):
        with self.assertRaises(ScopeError): assess_target("192.0.2.9", [80], ["192.0.2.10"])
    def test_invalid_ports_rejected(self):
        with self.assertRaises(ScopeError): assess_target("192.168.1.10", [0], ["192.168.1.10"])

if __name__ == "__main__": unittest.main()
