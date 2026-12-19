"""Check selection of a prebuilt comparison kernel without starting a VM."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import timerlab
from lab import ROOT, live


class KernelInput(unittest.TestCase):
    def test_explicit_path_reaches_preflight_and_custom_boot(self):
        image = "/home/test user/build output/bzImage"
        args = timerlab.parser().parse_args(["run", "--compare", "--custom-kernel", image])
        windows = runpy.run_path(str(ROOT / "trace/run-windows.py"))
        for kind in ("doctor", "custom", "baseline", "nsleep"):
            with self.subTest(kind=kind), patch("subprocess.run") as launch:
                launch.return_value.returncode = 0
                live.launcher(args, kind, ROOT / "runs" / "kernel input test" / kind)
                command = launch.call_args.args[0]
                if kind in ("baseline", "nsleep"):
                    self.assertNotIn("--custom-kernel", command)
                    continue
                with patch.object(sys, "argv", command[2:]), patch.object(sys, "platform", "win32"), \
                        patch("subprocess.check_output", return_value=b"guest\n"):
                    windows["main"]()
                wsl = launch.call_args.args[0]
                self.assertIn("CUSTOM_KERNEL=" + image, wsl)
                self.assertEqual("--require-pair" in wsl, kind == "doctor")

    def test_invalid_options_fail_before_live_capture(self):
        for args, message in ((["run", "--custom-kernel", "/my/image"], "requires a live --compare"),
                              (["doctor", "--compare", "--custom-kernel", "bzImage"], "absolute Linux path")):
            proc = subprocess.run([sys.executable, "-B", ROOT / "timerlab.py", *args],
                                  capture_output=True, encoding="utf-8", timeout=20)
            self.assertEqual(proc.returncode, 2)
            self.assertIn(message, proc.stderr)

    @unittest.skipUnless(os.name == "posix", "Linux kernel image discovery uses Bash")
    def test_image_precedence_and_no_fallback_for_bad_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "test home"
            lab = home / "lab"
            env = dict(os.environ, HOME=str(home), LAB_DIR=str(lab), CUSTOM_KERNEL="")

            def select():
                return subprocess.run(["bash", "-ec", "source scripts/lab-paths.sh; custom_kernel_path"],
                                      cwd=ROOT, env=env, text=True, capture_output=True, timeout=10)

            for image in (home / "ubuntu-kernel-build-output/bzImage", lab / "kbuild/arch/x86/boot/bzImage"):
                image.parent.mkdir(parents=True)
                image.write_bytes(b"test image")
                self.assertEqual(select().stdout.strip(), str(image))
            override = home / "another image"
            env["CUSTOM_KERNEL"] = str(override)
            self.assertNotEqual(select().returncode, 0)
            override.write_bytes(b"explicit image")
            self.assertEqual(select().stdout.strip(), str(override))


if __name__ == "__main__":
    unittest.main()
