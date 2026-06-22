import unittest

from aeb_relay import host_allowed, raw_query_tail


class RelayHelpersTest(unittest.TestCase):
    def test_raw_query_tail_preserves_nested_query(self):
        path = "/api/forward?url=https://api-kic.lgthinq.com/devices/1/state?x=1&y=2"
        self.assertEqual(
            raw_query_tail(path, "url"),
            "https://api-kic.lgthinq.com/devices/1/state?x=1&y=2",
        )

    def test_host_allowlist(self):
        patterns = ["*.lgthinq.com", "lgthinq.com"]
        self.assertTrue(host_allowed("api-kic.lgthinq.com", patterns))
        self.assertTrue(host_allowed("lgthinq.com", patterns))
        self.assertFalse(host_allowed("evil-lgthinq.com", patterns))
        self.assertFalse(host_allowed("api-kic.lgthinq.com.evil.test", patterns))
        self.assertFalse(host_allowed("example.com", patterns))


if __name__ == "__main__":
    unittest.main()
