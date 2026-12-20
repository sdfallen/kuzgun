"""Portable trust-policy tests and a native ACL probe (Windows only)."""
from pathlib import Path, PureWindowsPath
import stat
import asyncio
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from freefall.providers import chatgpt
from freefall.providers import windows_trust as wt

USER = "S-1-5-21-111-222-333-1001"
EVERYONE = "S-1-1-0"
OTHER = "S-1-5-21-111-222-333-1002"
READ = 0x80000000


class Policy(unittest.TestCase):
    def good(self, aces, owner=USER, strict=True):
        return wt.acl_is_trusted(owner, aces, USER, strict=strict)

    def test_current_user_system_admin_trusted_installer(self):
        self.assertTrue(self.good([wt.Ace(0, 0, wt.GENERIC_ALL, s)
                                   for s in wt.TRUSTED_SYSTEM | {USER}]))
        self.assertTrue(self.good([wt.Ace(0, 0, READ, EVERYONE)]))

    def test_app_container_grant_is_not_another_account(self):
        container = "S-1-15-2-3557520199-3666692283-3112367039-3524159787-2791857073-3163583606-3692855932"
        self.assertTrue(self.good([wt.Ace(0, 0, wt.GENERIC_ALL, container), wt.Ace(0, 0, wt.GENERIC_ALL, USER)]))
        self.assertFalse(self.good([wt.Ace(0, 0, wt.GENERIC_ALL, "S-1-15-3-1024-1")]))

    def test_owner_rights_only_for_verified_owner(self):
        ace = wt.Ace(0, 0, wt.GENERIC_ALL, "S-1-3-4")
        self.assertTrue(self.good([ace]))
        self.assertFalse(self.good([ace], owner=OTHER))

    def test_unknown_owner_and_null_acl(self):
        self.assertFalse(self.good([], owner=OTHER))
        self.assertFalse(self.good(None))
        self.assertFalse(wt.acl_is_trusted(USER, [], "", strict=True))

    def test_each_mutation_right_denied(self):
        for bit in [wt.DELETE, wt.WRITE_DAC, wt.WRITE_OWNER, wt.GENERIC_ALL,
                    wt.GENERIC_WRITE, wt.MAXIMUM_ALLOWED, wt.FILE_DELETE_CHILD,
                    wt.FILE_WRITE_EA, wt.FILE_WRITE_ATTRIBUTES,
                    wt.FILE_WRITE_DATA, wt.FILE_APPEND_DATA]:
            with self.subTest(bit=hex(bit)):
                self.assertFalse(self.good([wt.Ace(0, 0, bit, EVERYONE)]))

    def test_ancestor_creation_not_replacement(self):
        self.assertTrue(self.good([wt.Ace(0, 0, wt.FILE_APPEND_DATA, EVERYONE)], strict=False))
        self.assertFalse(self.good([wt.Ace(0, 0, wt.FILE_DELETE_CHILD, EVERYONE)], strict=False))
        self.assertFalse(self.good([wt.Ace(0, 0, wt.FILE_WRITE_ATTRIBUTES, EVERYONE)], strict=False))

    def test_unrecognised_effective_ace_and_inheritance(self):
        self.assertFalse(self.good([wt.Ace(5, 0, 0, "")]))
        self.assertTrue(self.good([wt.Ace(0, wt.INHERIT_ONLY, wt.GENERIC_ALL, EVERYONE)]))

    def test_deny_does_not_override_risky_allow_in_policy(self):
        aces = [wt.Ace(1, 0, wt.GENERIC_ALL, EVERYONE), wt.Ace(0, 0, wt.GENERIC_ALL, OTHER)]
        self.assertFalse(self.good(aces))


class FakePath(PureWindowsPath):
    attributes = {}
    modes = {}

    def lstat(self):
        return SimpleNamespace(st_mode=self.modes.get(str(self), stat.S_IFDIR),
                               st_file_attributes=self.attributes.get(str(self), 0))


class FakeAPI:
    def __init__(self, bad_at=None, *, fixed=True, fail=False):
        self.bad_at, self.fixed, self.fail = bad_at, fixed, fail

    def fixed_acl_volume(self, root):
        return self.fixed

    def current_sid(self):
        return USER

    def read_acl(self, path):
        if self.fail:
            raise OSError("fixture cannot read ACL")
        mask = wt.FILE_DELETE_CHILD if str(path) == self.bad_at else READ
        return USER, [wt.Ace(0, 0, mask, EVERYONE)]


class PathPolicy(unittest.TestCase):
    def setUp(self):
        self.exe = FakePath(r"C:\Users\Alice\tools\codex.exe")
        FakePath.modes = {str(self.exe): stat.S_IFREG}
        FakePath.attributes = {}

    def test_local_protected_native_path(self):
        self.assertTrue(wt.trusted_path(self.exe, directory=False, api=FakeAPI()))

    def test_each_ancestor_and_leaf(self):
        for part in [self.exe, *self.exe.parents]:
            with self.subTest(part=part):
                self.assertFalse(wt.trusted_path(self.exe, directory=False, api=FakeAPI(str(part))))

    def test_reparse_points_refused(self):
        for part in [self.exe, *self.exe.parents]:
            with self.subTest(part=part):
                FakePath.attributes = {str(part): wt.REPARSE_POINT}
                self.assertFalse(wt.trusted_path(self.exe, directory=False, api=FakeAPI()))

    def test_unc_relative_shim_alternate_stream(self):
        for bad in [r"\\server\share\codex.exe", r".\codex.exe", r"C:codex.exe",
                    r"C:\tools\codex.cmd", r"C:\tools\codex.exe:payload.exe",
                    r"C:\tools\..\codex.exe", r"C:\tools.\codex.exe"]:
            with self.subTest(bad=bad):
                self.assertFalse(wt.trusted_path(FakePath(bad), directory=False, api=FakeAPI()))

    def test_no_acl_or_unreadable(self):
        self.assertFalse(wt.trusted_path(self.exe, directory=False, api=FakeAPI(fixed=False)))
        self.assertFalse(wt.trusted_path(self.exe, directory=False, api=FakeAPI(fail=True)))


class ProviderIntegration(unittest.TestCase):
    def test_windows_native_check_and_path_dispatch(self):
        with patch.object(chatgpt.sys, "platform", "win32"), \
             patch.object(wt, "available", return_value=True), \
             patch.object(wt, "trusted_path", return_value=True) as trust:
            self.assertIsNone(chatgpt.ownership_issue())
            exe = str(Path.cwd() / "codex.exe")
            self.assertEqual(chatgpt.trusted_executable(exe), exe)
            self.assertFalse(trust.call_args.kwargs["directory"])
        with patch.object(chatgpt.sys, "platform", "win32"), patch.object(wt, "available", return_value=False):
            self.assertIn("ACL", chatgpt.ownership_issue())
            self.assertIsNone(chatgpt.find_codex())

    def test_windows_keeps_required_env_not_secret_or_untrusted_path(self):
        env = {"SystemRoot": r"C:\Windows", "USERPROFILE": r"C:\Users\Alice",
               "OPENAI_API_KEY": "fixture-secret", "NODE_OPTIONS": "fixture", "PATH": "untrusted"}
        with patch.object(chatgpt.sys, "platform", "win32"), \
             patch.object(wt, "system_dirs", return_value=["safe"]), \
             patch.object(chatgpt, "_candidate_dirs", return_value=[]), \
             patch.object(chatgpt.os.path, "isdir", return_value=True), \
             patch.object(chatgpt, "_safe_owner", side_effect=lambda x: str(x) == "safe"):
            result = chatgpt.child_env("codex.exe", env)
        self.assertEqual(result["SYSTEMROOT"], r"C:\Windows")
        self.assertEqual(result["USERPROFILE"], r"C:\Users\Alice")
        self.assertEqual(result["PATH"], "safe")
        self.assertNotIn("OPENAI_API_KEY", result)
        self.assertNotIn("NODE_OPTIONS", result)


    def test_windows_discovery_has_native_npm_paths_not_shims(self):
        with patch.object(chatgpt.sys, "platform", "win32"):
            paths = chatgpt._candidate_dirs(PureWindowsPath(r"C:\Users\Alice"))
        self.assertTrue(any("codex-win32-x64" in p and p.endswith(r"\bin") for p in paths))
        self.assertTrue(any("codex-win32-arm64" in p and p.endswith(r"\codex") for p in paths))
        self.assertFalse(any(p.endswith(".cmd") for p in paths))

    def test_windows_launch_refuses_untrusted_workdir_before_subprocess(self):
        with patch.object(chatgpt.sys, "platform", "win32"), \
             patch.object(chatgpt, "trusted_executable", return_value="codex.exe"), \
             patch.object(chatgpt, "_safe_owner", return_value=False), \
             patch.object(chatgpt.subprocess, "run") as run, \
             patch.object(chatgpt.asyncio, "create_subprocess_exec") as start:
            self.assertIsNone(chatgpt._run(["codex.exe", "login", "status"]))
            transport = chatgpt.ProcessTransport(["codex.exe"], cwd="unsafe", env={})
            with self.assertRaisesRegex(chatgpt.ProviderError, "Windows ACLs"):
                asyncio.run(transport.start())
            run.assert_not_called()
            start.assert_not_called()


@unittest.skipIf(sys.platform == "win32", "POSIX regression fixture")
class PosixRegression(unittest.TestCase):
    def test_native_posix_trust_and_rejection_remain(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "bin"
            folder.mkdir(mode=0o700)
            exe = folder / "codex"
            exe.write_text("#!/bin/sh\n", encoding="utf-8")
            exe.chmod(0o700)
            self.assertEqual(chatgpt.trusted_executable(exe), str(exe))
            self.assertEqual(chatgpt.find_codex(env={"FREEFALL_CODEX_BIN": str(exe)}), str(exe))
            exe.chmod(0o777)
            self.assertIsNone(chatgpt.trusted_executable(exe))
            exe.chmod(0o700)
            folder.chmod(0o777)
            self.assertIsNone(chatgpt.trusted_executable(exe))
            folder.chmod(0o700)


@unittest.skipUnless(sys.platform == "win32", "native Win32 ACL test")
class NativeWindows(unittest.TestCase):
    def test_current_sid_and_acl_read(self):
        api = wt.WindowsApi()
        self.assertTrue(api.current_sid().startswith("S-1-"))
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "fixture.txt"
            sample.write_text("test", encoding="utf-8")
            owner, aces = api.read_acl(sample)
            self.assertTrue(owner.startswith("S-1-"))
            self.assertIsNotNone(aces)

    def test_native_private_directory_owner_rights(self):
        api = wt.WindowsApi()
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "private"
            sample.mkdir(mode=0o700)
            owner, aces = api.read_acl(sample)
            self.assertTrue(wt.acl_is_trusted(owner, aces, api.current_sid(), strict=True))

    def test_explicit_everyone_write_refused(self):
        api = wt.WindowsApi()
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "fixture.txt"
            sample.write_text("test", encoding="utf-8")
            # Only modify this disposable fixture, never a real executable.
            icacls = Path(api.system_dirs()[0]) / "icacls.exe"
            subprocess.run([str(icacls), str(sample), "/grant", "*S-1-1-0:(M)"],
                           check=True, capture_output=True)
            owner, aces = api.read_acl(sample)
            self.assertFalse(wt.acl_is_trusted(owner, aces, api.current_sid(), strict=True))


if __name__ == "__main__":
    unittest.main()
