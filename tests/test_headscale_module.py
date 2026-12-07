import json
import re
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "integrations/headscale"


class HeadscaleModuleTest(unittest.TestCase):
    def test_image_is_pinned_by_version_and_digest(self):
        compose = (MODULE / "compose.yml").read_text(encoding="utf-8")
        self.assertRegex(compose, r"image: headscale/headscale:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}")

    def test_published_port_is_bound_to_one_required_address(self):
        compose = (MODULE / "compose.yml").read_text(encoding="utf-8")
        ports = re.findall(r'-\s+"([^"]+):8080"', compose)
        self.assertEqual(len(ports), 1)
        self.assertTrue(ports[0].startswith("${HEADSCALE_BIND:?"), ports[0])
        self.assertNotIn("0.0.0.0:", compose)

    def test_config_template_holds_no_secret_and_no_open_listener_outside_the_container(self):
        text = (MODULE / "config.yaml.template").read_text(encoding="utf-8")
        for needle in ("client_secret:", "password", "private_key:"):
            self.assertNotIn(needle, text)
        self.assertIn("client_secret_path", text)
        self.assertIn("metrics_listen_addr: 127.0.0.1", text)
        self.assertIn("grpc_allow_insecure: false", text)
        self.assertIn("v4: 100.100.0.0/16", text)

    def test_policy_denies_by_default_and_phones_cannot_reach_each_other(self):
        raw = (MODULE / "policy.hujson").read_text(encoding="utf-8")
        policy = json.loads(re.sub(r"^\s*//.*$", "", raw, flags=re.M))
        for rule in policy["acls"]:
            self.assertEqual(rule["action"], "accept")
        client_rules = [r for r in policy["acls"] if "tag:phone" in r["src"]]
        self.assertEqual(len(client_rules), 1)
        self.assertEqual(client_rules[0]["dst"], ["tag:server:443"])
        for tag in ("tag:admin", "tag:phone", "tag:thinclient", "tag:server"):
            self.assertIn(tag, policy["tagOwners"])


if __name__ == "__main__":
    unittest.main()
