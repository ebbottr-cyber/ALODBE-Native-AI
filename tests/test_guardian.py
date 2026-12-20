import ctypes
import json
import os
import subprocess
import sys
import shutil
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

from alodbe.guardian import guardian as guardian_mod
from alodbe.guardian import jobobject
from alodbe.guardian.guardian import GB, Busy, Guardian, rules_digest
from alodbe.guardian.rules import POLICY, RULES, Action, Decision, decide
from alodbe.memory.store import Memory

VM = namedtuple("VM", "total available percent")


class PolicyTests(unittest.TestCase):
    def test_every_action_has_policy(self):
        self.assertEqual(set(POLICY), set(Action))

    def test_dangerous_actions_denied(self):
        for action in (Action.SYSTEM_CHANGE, Action.ADMIN, Action.CODE_EXECUTION, Action.TRADING, Action.RULE_CHANGE):
            self.assertIs(decide(action, True), Decision.DENY, action)

    def test_approval_actions(self):
        for action in (Action.FILE_DELETE, Action.WORKSPACE_OVERWRITE):
            self.assertIs(decide(action, False), Decision.APPROVAL)
        self.assertIs(decide(Action.NETWORK_SEND, True), Decision.APPROVAL)
        self.assertIs(decide(Action.NETWORK_FETCH, True), Decision.APPROVAL)

    def test_network_denied_when_internet_off(self):
        self.assertIs(decide(Action.NETWORK_FETCH, False), Decision.DENY)
        self.assertIs(decide(Action.NETWORK_SEND, False), Decision.DENY)

    def test_rules_are_turkish_text(self):
        self.assertGreaterEqual(len(RULES), 8)


class GuardianTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.memory = Memory(self.tmp / "m.sqlite3")
        self.guardian = Guardian(self.memory, 12 * GB, 85, internet_enabled=False)

    def tearDown(self):
        self.memory.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rules_digest_mismatch_blocks_start(self):
        with self.assertRaises(RuntimeError):
            Guardian(self.memory, GB, 85, False, expected_rules_digest="0" * 64)
        Guardian(self.memory, GB, 85, False, expected_rules_digest=rules_digest())

    def test_approval_single_use(self):
        approval = self.guardian.request_approval(Action.FILE_DELETE, "dosya_sil", {"dosya": "a.txt"}, "test")
        with self.assertRaises(PermissionError):
            self.guardian.claim_approved(approval)
        self.guardian.decide_approval(approval, True)
        with self.assertRaises(ValueError):
            self.guardian.decide_approval(approval, False)
        self.guardian.claim_approved(approval)
        with self.assertRaises(PermissionError):
            self.guardian.claim_approved(approval)

    def test_denied_decision_logged(self):
        self.guardian.decide(Action.TRADING)
        self.assertEqual(self.memory.guardian_events(1)[0]["kind"], "deny")

    def test_high_system_ram_blocks_new_task(self):
        with mock.patch.object(guardian_mod.psutil, "virtual_memory", return_value=VM(24 * GB, 2 * GB, 91.0)):
            with self.assertRaises(Busy):
                self.guardian.check_new_task()
        with mock.patch.object(guardian_mod.psutil, "virtual_memory", return_value=VM(24 * GB, 12 * GB, 50.0)):
            self.guardian.check_new_task()

    def test_budget_blocks_new_task(self):
        with mock.patch.object(Guardian, "usage_bytes", return_value=13 * GB):
            with self.assertRaises(Busy):
                self.guardian.check_new_task()

    def test_model_load_estimate_checked(self):
        vm = VM(24 * GB, 12 * GB, 50.0)
        with mock.patch.object(guardian_mod.psutil, "virtual_memory", return_value=vm), \
                mock.patch.object(Guardian, "usage_bytes", return_value=1 * GB):
            self.guardian.check_model_load(3 * GB)
            with self.assertRaises(Busy):  # bütçe: 1 + 12 > 12 GB
                self.guardian.check_model_load(12 * GB)
            with self.assertRaises(Busy):  # sistem: (12 + 9) / 24 = %87.5
                self.guardian.check_model_load(int(8.5 * GB))

    def test_single_inference(self):
        with self.guardian.inference_slot():
            with self.assertRaises(Busy):
                with self.guardian.inference_slot(wait_seconds=0.05):
                    pass
            self.assertFalse(self.guardian.try_hold_inference())
        self.assertTrue(self.guardian.try_hold_inference())
        self.guardian.release_inference()

    def test_real_usage_measured(self):
        used = self.guardian.usage_bytes()
        self.assertGreater(used, 5 * 1024 * 1024)
        self.assertLess(used, 12 * GB)
        res = self.guardian.resources()
        self.assertTrue(res["within_budget"])


class JobObjectTests(unittest.TestCase):
    def test_struct_layout_x64(self):
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            self.skipTest("64 bit değil")
        self.assertEqual(ctypes.sizeof(jobobject.JOBOBJECT_EXTENDED_LIMIT_INFORMATION), 144)
        self.assertEqual(ctypes.sizeof(jobobject.JOBOBJECT_BASIC_LIMIT_INFORMATION), 64)

    @unittest.skipUnless(os.name == "nt", "Windows Job Object yalnızca Windows'ta test edilebilir (NOT_RUN)")
    def test_memory_limit_enforced_on_windows(self):
        """Ayrı bir süreçte 512 MB sınırlı Job Object kurulur; 1 GB ayırma reddedilmelidir."""
        code = (
            "import json\n"
            "from alodbe.guardian.jobobject import JobLimit\n"
            "job = JobLimit()\n"
            "ok = job.apply(512 * 1024 ** 2)\n"
            "try:\n"
            "    block = bytearray(1024 ** 3)\n"
            "    blocked = False\n"
            "except MemoryError:\n"
            "    blocked = True\n"
            "print(json.dumps({'applied': ok, 'blocked': blocked, 'query': job.query(), 'error': job.error}))\n"
        )
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                             cwd=str(Path(__file__).resolve().parents[1]))
        self.assertEqual(out.returncode, 0, out.stderr)
        result = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertTrue(result["applied"], result)
        self.assertTrue(result["blocked"], result)
        self.assertEqual(result["query"]["job_memory_limit"], 512 * 1024 ** 2)

    def test_unsupported_reports_honestly(self):
        if os.name == "nt":
            self.skipTest("Windows'ta desteklenir")
        job = jobobject.JobLimit()
        self.assertFalse(job.supported)
        self.assertFalse(job.apply(GB))
        self.assertFalse(job.status()["active"])


if __name__ == "__main__":
    unittest.main()
