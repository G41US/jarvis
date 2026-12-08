import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "app"))
from autonomy_web_safety import UnsafeURL, validate_public_http_url


class URLSafetyTests(unittest.TestCase):
    def resolver(self, host, port, type=None):
        return [(None, None, None, None, ("93.184.216.34", port))]

    def test_public_https_url_is_allowed(self):
        self.assertEqual(validate_public_http_url("https://example.com/path", self.resolver), "https://example.com/path")

    def test_loopback_and_private_literals_are_blocked(self):
        for url in ("http://127.0.0.1/admin", "http://10.0.0.1/", "http://[::1]/", "http://169.254.169.254/"):
            with self.subTest(url=url), self.assertRaises(UnsafeURL):
                validate_public_http_url(url)

    def test_private_dns_resolution_is_blocked(self):
        def private(host, port, type=None):
            return [(None, None, None, None, ("192.168.1.10", port))]
        with self.assertRaises(UnsafeURL):
            validate_public_http_url("https://internal.example", private)

    def test_mixed_public_and_private_dns_is_blocked(self):
        def mixed(host, port, type=None):
            return [(None, None, None, None, ("93.184.216.34", port)),
                    (None, None, None, None, ("10.0.0.8", port))]
        with self.assertRaises(UnsafeURL):
            validate_public_http_url("https://example.com", mixed)

    def test_non_http_credentials_and_nonstandard_ports_are_blocked(self):
        for url in ("file:///etc/passwd", "https://user:pass@example.com", "https://example.com:8443"):
            with self.subTest(url=url), self.assertRaises(UnsafeURL):
                validate_public_http_url(url, self.resolver)

    def test_local_hostnames_are_blocked(self):
        for url in ("http://localhost", "http://printer.local", "http://x.localhost"):
            with self.subTest(url=url), self.assertRaises(UnsafeURL):
                validate_public_http_url(url)


if __name__ == "__main__":
    unittest.main()
