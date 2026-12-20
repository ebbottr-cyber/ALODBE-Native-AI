import os
import unittest

from alodbe import config as config_mod
from tests.helpers import ROOT, TempRoot


class ConfigTests(TempRoot):
    def test_shipped_defaults(self):
        cfg = config_mod.load(root=ROOT)
        self.assertEqual(cfg.host, "127.0.0.1")
        self.assertEqual(cfg.port, 8765)
        self.assertEqual(cfg.model["context"], 4096)
        self.assertEqual(cfg.ram_budget_bytes, 10 * 1024 ** 3)
        self.assertEqual(cfg.system_ram_limit_percent, 85)
        self.assertFalse(cfg.internet_enabled)
        self.assertFalse(cfg.autonomous_enabled)

    def test_context_8192_allowed_64k_rejected(self):
        self.write_config("[model]\ncontext = 8192\n")
        self.assertEqual(self.load_config().model["context"], 8192)
        self.write_config("[model]\ncontext = 65536\n")
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_ram_budget_cannot_exceed_10gb(self):
        self.write_config("[guardian]\nram_budget_gb = 12\n")
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_system_limit_cannot_exceed_85(self):
        self.write_config("[guardian]\nsystem_ram_limit_percent = 95\n")
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_remote_host_rejected(self):
        self.write_config('[server]\nhost = "0.0.0.0"\n')
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_unknown_keys_rejected(self):
        self.write_config("[guardian]\nallow_admin = true\n")
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()
        self.write_config("[trading]\nenabled = true\n")
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_upgrade_config_tightens_only(self):
        self.write_config("# eski\n[guardian]\nram_budget_gb = 12  # yorum\nsystem_ram_limit_percent = 80\n")
        path = self.tmp / "config" / "alodbe.toml"
        self.assertEqual(config_mod.upgrade_file(path), ["guardian.ram_budget_gb 12 -> 10"])
        text = path.read_text(encoding="utf-8")
        self.assertIn("# yorum", text)
        self.assertIn("system_ram_limit_percent = 80", text)
        self.assertEqual(self.load_config().ram_budget_bytes, 10 * 1024 ** 3)
        self.write_config("[guardian]\nram_budget_gb = 6\n")
        self.assertEqual(config_mod.upgrade_file(path), [])  # daha sıkı değer gevşetilmez
        self.assertEqual(self.load_config().ram_budget_bytes, 6 * 1024 ** 3)

    def test_bool_type_enforced(self):
        self.write_config('[internet]\nenabled = "evet"\n')
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_data_dir_env_override(self):
        os.environ["ALODBE_DATA"] = str(self.tmp / "baska")
        try:
            self.assertEqual(self.load_config().data_dir, self.tmp / "baska")
        finally:
            del os.environ["ALODBE_DATA"]


if __name__ == "__main__":
    unittest.main()
