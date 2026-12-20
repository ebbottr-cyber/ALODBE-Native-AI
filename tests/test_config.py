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
        self.assertEqual(cfg.ram_budget_bytes, 12 * 1024 ** 3)
        self.assertEqual(cfg.system_ram_limit_percent, 85)
        self.assertFalse(cfg.internet_enabled)
        self.assertFalse(cfg.autonomous_enabled)

    def test_context_8192_allowed_64k_rejected(self):
        self.write_config("[model]\ncontext = 8192\n")
        self.assertEqual(self.load_config().model["context"], 8192)
        self.write_config("[model]\ncontext = 65536\n")
        with self.assertRaises(config_mod.ConfigError):
            self.load_config()

    def test_ram_budget_cannot_exceed_12gb(self):
        self.write_config("[guardian]\nram_budget_gb = 16\n")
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
