"""Run with `npm test`."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app as manage
import dns_records

CREDS = {"client_id": "id1", "client_secret": "s1"}


def result(code=0, stderr=""):
    return subprocess.CompletedProcess([], code, "", stderr)


class ManageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / ".env").write_text(
            "DATA_DIR=./data\nAUTH_ZITADEL_ID=\nAUTH_ZITADEL_SECRET=\n")
        (self.dir / "pat").write_text("token")
        for name, value in {"ENV_FILE": self.dir / ".env",
                            "LOCK_FILE": self.dir / "lock",
                            "PAT_FILE": self.dir / "pat"}.items():
            patcher = mock.patch.object(manage, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = manage.app.test_client()

    def install(self, compose):
        with mock.patch.object(manage, "register_zitadel_app", return_value=CREDS) as reg, \
                mock.patch.object(manage, "_compose", return_value=compose):
            return self.client.post("/install/run"), reg

    def test_install_stores_credentials_and_locks(self):
        response, _ = self.install(result())
        self.assertEqual(response.status_code, 200)
        self.assertIn("AUTH_ZITADEL_ID=id1\nAUTH_ZITADEL_SECRET=s1\n",
                      (self.dir / ".env").read_text())
        self.assertFalse((self.dir / "pat").exists())
        self.assertEqual(self.client.get("/install").status_code, 410)
        self.assertEqual(self.client.post("/install/run").status_code, 410)

    def test_failed_install_can_be_repeated_without_registering_twice(self):
        response, _ = self.install(result(1, "boom"))
        self.assertEqual(response.status_code, 500)
        self.assertIn(b"boom", response.data)
        self.assertEqual(self.client.get("/install").status_code, 200)
        response, register = self.install(result())
        self.assertEqual(response.status_code, 200)
        register.assert_not_called()

    def test_cross_site_post_is_rejected(self):
        response = self.client.post("/settings/save", data={"data_dir": "/mnt/x"},
                                    headers={"Origin": "https://evil.test"})
        self.assertEqual(response.status_code, 403)

    def test_settings_validates_path(self):
        bad = self.client.post("/settings/save", data={"data_dir": "/x\nA=b"})
        self.assertEqual(bad.status_code, 400)
        good = self.client.post("/settings/save", data={"data_dir": "/mnt/x"},
                                headers={"Origin": "http://localhost"})
        self.assertEqual(good.status_code, 200)
        self.assertIn("DATA_DIR=/mnt/x\n", (self.dir / ".env").read_text())

    def test_failed_update_is_reported(self):
        with mock.patch.object(manage, "_compose", return_value=result(1, "no such tag")):
            response = self.client.post("/updates/run", data={"service": "redis"})
        self.assertIn(b"failed: no such tag", response.data)


ZONE = """
sel._domainkey.x.test. IN TXT (
    "v=DKIM1; k=rsa; p=AAA"
    "bbb"
)
x.test. IN TXT "v=spf1 mx -all"
x.test. IN MX 10 mail.x.test.
mta-sts.x.test. IN CNAME mail.x.test.
"""


class DnsTest(unittest.TestCase):
    def check(self, live, *record):
        with mock.patch.object(dns_records, "lookup", return_value=live):
            return dns_records.check(*record)[0]

    def test_parse_joins_split_dkim_key(self):
        records = dns_records.parse_zone(ZONE)
        self.assertEqual(len(records), 4)
        self.assertEqual(records[0], ("sel._domainkey.x.test", "TXT",
                                      "v=DKIM1; k=rsa; p=AAAbbb"))

    def test_spf(self):
        spf = ("x.test", "TXT", "v=spf1 mx -all")
        self.assertEqual(self.check(["google-verify=1", "v=spf1 mx -all"], *spf), "ok")
        self.assertEqual(self.check(["google-verify=1"], *spf), "missing")
        self.assertEqual(self.check(["v=spf1 mx ~all"], *spf), "different")
        # two SPF records make both invalid
        self.assertEqual(self.check(["v=spf1 mx -all", "v=spf1 -all"], *spf), "different")

    def test_dkim_ignores_spacing_but_not_case(self):
        dkim = ("s._domainkey.x.test", "TXT", "v=DKIM1; k=rsa; p=AAAbbb")
        self.assertEqual(self.check(["v=DKIM1;k=rsa;p=AAAbbb"], *dkim), "ok")
        self.assertEqual(self.check(["v=DKIM1; k=rsa; p=aaabbb"], *dkim), "different")

    def test_leftover_mx_is_reported(self):
        mx = ("x.test", "MX", "10 mail.x.test.")
        self.assertEqual(self.check(["10 mail.x.test."], *mx), "ok")
        self.assertEqual(self.check(["10 mail.x.test.", "5 old.test."], *mx), "different")

    def test_page_works_before_stalwart_is_set_up(self):
        with mock.patch.object(dns_records, "stalwart_zone", side_effect=RuntimeError("boot")), \
                mock.patch.object(dns_records, "lookup", return_value=[]), \
                mock.patch.object(manage, "_get_key", return_value=""):
            page = manage.app.test_client().get("/dns")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"DKIM is not available yet", page.data)
        self.assertIn(b"v=spf1 mx -all", page.data)


if __name__ == "__main__":
    unittest.main()
