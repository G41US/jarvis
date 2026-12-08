import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "app"))
from autonomy_safe_fetch import fetch_page
from autonomy_web_safety import UnsafeURL


class SafeFetchTests(unittest.TestCase):
    def test_private_dns_is_rejected_before_request(self):
        with patch("socket.getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))]):
            with self.assertRaises(UnsafeURL):
                fetch_page("https://example.com/")

    def test_fetch_revalidates_redirect_targets(self):
        with patch("autonomy_safe_fetch._request", side_effect=[
            (302, [("Location", "http://127.0.0.1/private")], b""),
        ]), patch("socket.getaddrinfo", return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            with self.assertRaises(UnsafeURL):
                fetch_page("https://example.com/")


if __name__ == "__main__":
    unittest.main()
