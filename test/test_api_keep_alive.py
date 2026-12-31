import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ApiKeepAliveTest(unittest.TestCase):
    def test_the_apis_keep_idle_connections_longer_than_their_callers(self):
        values = (ROOT / "helm" / "openg2p-participant-registry" / "values.yaml").read_text(encoding="utf-8")
        for api in ("staffApi", "partnerApi"):
            section = re.split(r"^  \w+:", values.split(f"\n  {api}:", 1)[1], maxsplit=1, flags=re.MULTILINE)[0]
            match = re.search(r"^      GUNICORN_CMD_ARGS: '--keep-alive ([0-9]+)'\r?$", section, re.MULTILINE)
            self.assertIsNotNone(match, f"{api}.envVars must set gunicorn's --keep-alive")
            self.assertGreater(int(match.group(1)), 3600, "must exceed Envoy's 1-hour idle default")

    def test_the_staff_screens_keep_idle_connections_longer_than_the_ingress(self):
        values = (ROOT / "helm" / "openg2p-participant-registry" / "values.yaml").read_text(encoding="utf-8")
        match = re.search(r"^      KEEP_ALIVE_TIMEOUT: '([0-9]+)'$", values.split("\n  staffUi:", 1)[1], re.MULTILINE)
        self.assertIsNotNone(match, "staffUi.envVars must set KEEP_ALIVE_TIMEOUT as a quoted string")
        self.assertGreater(int(match.group(1)), 3_600_000, "must exceed Envoy's 1-hour idle default")


if __name__ == "__main__":
    unittest.main()
