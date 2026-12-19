import base64
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import transfer_env as tool


def checkout(root):
    (root / "backend/app").mkdir(parents=True)
    (root / "backend/ops").mkdir()
    (root / "frontend/src").mkdir(parents=True)
    (root / "admin").mkdir()
    (root / "hardhat.config.ts").touch()
    (root / ".gitignore").write_text(".env\n.env.local\n")
    subprocess.run(["git", "init", "-q"], check=True, cwd=root)
    return root


class CheckoutTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.source = checkout(self.base / "source")
        self.target = checkout(self.base / "user's $HOME demo")
        self.names = list(tool.FILES.values())
        for index, name in enumerate(self.names):
            (self.source / name).write_bytes(b"DUMMY=only-a-test\r\n\xff" + bytes([index]))

    def command(self):
        return tool.ssh_command("tester@host", str(self.target), 2200, self.names)


class TransferTest(CheckoutTest):
    def test_default_and_opt_in(self):
        with patch.object(sys, "argv", ["transfer_env.py", "host", "~/demo"]), \
                patch.object(tool, "transfer") as run, patch("builtins.print"):
            tool.main()
            self.assertEqual(run.call_args.args[2:], (["backend/.env", "frontend/.env"], False))
            sys.argv.extend(["--files", "hardhat", "hardhat", "--send"])
            tool.main()
            self.assertEqual(run.call_args.args[2:], ([".env"], True))

    def test_ssh_arguments(self):
        path = "/home/user's dir/$(echo test)"
        command = tool.ssh_command("tester@host", path, 2200, self.names)
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertIn("-T", command)
        self.assertEqual(command[-4:-1], ["-p", "2200", "tester@host"])
        self.assertEqual(shlex.split(command[-1])[4:], [path, *self.names])
        self.assertNotIn("only-a-test", str(command))
        for bad in ["-oProxyCommand=bad", "host;echo", "host name", "user@-host"]:
            with self.assertRaises(SystemExit):
                tool.ssh_command(bad, path, None, self.names)

    def test_check_does_not_open_files(self):
        check = "import sys; print('thebluemaroon-env-ready',flush=True); assert not sys.stdin.buffer.read()"
        fake = [sys.executable, "-c", check]
        with patch.object(Path, "open", side_effect=AssertionError):
            tool.transfer(fake, self.source, self.names, False)

    def test_rejected_before_read_and_untrusted_output_hidden(self):
        reject = "import sys; print('thebluemaroon-env-ready', file=sys.stderr); print('untrusted-output')"
        fake = [sys.executable, "-c", reject]
        with patch.object(Path, "open", side_effect=AssertionError), self.assertRaises(SystemExit) as exc:
            tool.transfer(fake, self.source, self.names, True)
        self.assertNotIn("untrusted-output", str(exc.exception))

    def test_swapped_source_after_check(self):
        sources = tool.check_source(self.source, self.names)
        path = self.source / self.names[0]
        path.rename(path.with_suffix(".old"))
        path.write_bytes(b"replacement")
        with self.assertRaisesRegex(SystemExit, "changed"):
            tool.encode_files(sources)

    def test_sender_bytes_and_receipt(self):
        code = (
            "import base64,json,sys; print('thebluemaroon-env-ready',flush=True); "
            "data=json.load(sys.stdin); assert len(data)==6; "
            "assert base64.b64decode(data[0])==b'DUMMY=only-a-test\\r\\n\\xff\\x00'; print('saved')"
        )
        tool.transfer([sys.executable, "-c", code], self.source, self.names, True)

    def test_shortened_send_flag_rejected(self):
        with patch.object(sys, "argv", ["transfer_env.py", "host", "~/demo", "--s"]), \
                patch.object(tool, "transfer") as run, patch("sys.stderr"), self.assertRaises(SystemExit):
            tool.main()
        run.assert_not_called()

    def test_missing_and_hard_linked_sources(self):
        path = self.source / self.names[0]
        path.unlink()
        with self.assertRaises(SystemExit):
            tool.check_source(self.source, self.names)
        os.link(self.source / self.names[1], path)
        with self.assertRaises(SystemExit):
            tool.check_source(self.source, self.names)

    def test_unignored_source(self):
        (self.source / ".gitignore").write_text("!.env\n")
        with self.assertRaisesRegex(SystemExit, "Git"):
            tool.check_source(self.source, self.names)


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux receiver")
class ReceiverTest(CheckoutTest):
    def run_transfer(self, send=True):
        tool.transfer(["sh", "-c", self.command()[-1]], self.source, self.names, send)

    def test_exact_round_trip_and_modes(self):
        self.run_transfer(False)
        self.assertFalse(any((self.target / name).exists() for name in self.names))
        self.run_transfer()
        for name in self.names:
            dest = self.target / name
            self.assertEqual(dest.read_bytes(), (self.source / name).read_bytes())
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o600)

    def test_conflict_prevents_entire_send(self):
        existing = self.target / self.names[-1]
        existing.write_bytes(b"keep")
        with self.assertRaisesRegex(SystemExit, "Already exists"):
            self.run_transfer()
        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertFalse((self.target / self.names[0]).exists())

    def test_tracked_target_with_missing_worktree_file(self):
        name = self.names[-1]
        path = self.target / name
        path.touch()
        subprocess.run(["git", "add", "-f", "--", name], cwd=self.target, check=True)
        path.unlink()
        with self.assertRaisesRegex(SystemExit, "Linux Git"):
            self.run_transfer()
        self.assertFalse(path.exists())

    def test_linked_ancestor(self):
        folder = self.target / "backend"
        folder.rename(self.target / "elsewhere")
        folder.symlink_to(self.target / "elsewhere", target_is_directory=True)
        self.names = ["backend/ops/.env"]
        with self.assertRaises(SystemExit):
            self.run_transfer()
        self.assertFalse((folder / "ops/.env").exists())

    def test_existing_broken_symlink(self):
        (self.target / ".env").symlink_to("missing")
        with self.assertRaisesRegex(SystemExit, "Already exists"):
            self.run_transfer()
        self.assertFalse((self.target / "missing").exists())

    def test_wrong_checkout(self):
        (self.target / "hardhat.config.ts").unlink()
        with self.assertRaisesRegex(SystemExit, "checkout"):
            self.run_transfer()

    def test_late_conflict_preserves_other_file_and_rolls_back(self):
        with subprocess.Popen(["sh", "-c", self.command()[-1]], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            self.assertEqual(proc.stdout.readline(), b"thebluemaroon-env-ready\n")
            conflict = self.target / self.names[-1]
            conflict.write_bytes(b"keep")
            payload = json.dumps([base64.b64encode(b"test").decode()] * len(self.names))
            proc.communicate(payload.encode(), timeout=10)
            self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(conflict.read_bytes(), b"keep")
        self.assertFalse(any((self.target / name).exists() for name in self.names[:-1]))


if __name__ == "__main__":
    unittest.main()
