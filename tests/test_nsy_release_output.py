import gzip
import hashlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build-openwrt-NSY-G68-PLUS.yml"


class NsyReleaseOutputTests(unittest.TestCase):
    def test_diagnostic_upload_is_separate_from_release(self):
        workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
        option = workflow["on"]["workflow_dispatch"]["inputs"]["DSA_DIAG"]
        self.assertEqual((option["type"], option["default"]), ("boolean", "false"))
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.DSA_DIAG",
                      workflow["env"]["DSA_DIAG"])
        steps = {step["name"]: step for step in workflow["jobs"]["build"]["steps"]}
        self.assertEqual(next(iter(steps)), "Validate diagnostic mode")
        self.assertIn("env.DSA_DIAG == 'true' && env.SWMODE != 'dsa'",
                      steps["Validate diagnostic mode"]["if"])
        for name in ("Organize files", "Generate release tag", "Upload OpenWrt to Release"):
            self.assertIn("env.DSA_DIAG == 'false'", steps[name]["if"])
        upload = steps["Upload DSA diagnostic image"]
        self.assertIn("env.DSA_DIAG == 'true' && steps.diag.outcome == 'success'", upload["if"])
        self.assertEqual(upload["with"]["retention-days"], "3")
        self.assertEqual(upload["with"]["path"], "${{ env.OPENWRT_PATH }}/g68-dsa-diag/")

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("debugfs"), "requires e2fsprogs")
    def test_diagnostic_artifact_checks_real_partition_and_only_includes_ext4(self):
        steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["build"]["steps"]
        script = next(step["run"] for step in steps if step["name"] == "Verify DSA diagnostic image")
        board = ROOT / "NSY-G68-PLUS"
        (ROOT / ".tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as temp:
            build = Path(temp)
            (build / "tmp").mkdir()
            root = build / "files"
            for path in ("etc/init.d", "etc/rc.d", "usr/sbin", "etc/board.d"):
                (root / path).mkdir(parents=True)
            programs = {"etc/init.d/g68-dsa-diag": "g68-dsa-diag.init",
                        "usr/sbin/g68-dsa-diag": "g68-dsa-diag.sh"}
            for dest, source in programs.items():
                shutil.copyfile(board / "diagnostics" / source, root / dest)
            (root / "etc/rc.d/S19g68-dsa-diag").symlink_to("../init.d/g68-dsa-diag")
            network = board / "userpatches/target/linux/rockchip/armv8/base-files/etc/board.d"
            shutil.copyfile(network / "02_network.dsa", root / "etc/board.d/02_network")
            fs = build / "rootfs"
            subprocess.run(["mkfs.ext4", "-q", "-F", "-d", root, fs, "8M"], check=True)

            def debug(command):
                subprocess.run(["debugfs", "-w", "-R", command, fs], check=True, capture_output=True)

            # DrvFS may expose 0777 regardless of the source permissions.
            for dest in programs:
                debug(f"set_inode_field /{dest} mode 0100755")
            mbr = bytearray(2048 * 512)
            mbr[510:512] = b"\x55\xaa"
            struct.pack_into("<II", mbr, 470, 2048, fs.stat().st_size // 512)
            env = dict(os.environ, OPENWRT_PATH=temp, GITHUB_WORKSPACE=str(ROOT), GITHUB_SHA="test")
            (build / "test-nsy_g68-plus-squashfs-sysupgrade.img.gz").touch()
            artifact = build / "g68-dsa-diag"

            def package():
                src = build / "test-nsy_g68-plus-ext4-sysupgrade.img.gz"
                src.write_bytes(gzip.compress(mbr + fs.read_bytes()) + b"fwtool metadata")
                return subprocess.run(["bash", "-e", "-c", script], cwd=build, env=env,
                                      capture_output=True, text=True)

            result = package()
            self.assertEqual(result.returncode, 0, result.stderr)
            image = artifact / "g68-dsa-diag-ext4-sysupgrade.img.gz"
            info = artifact / "g68-dsa-diag-partition.txt"
            self.assertEqual(set(artifact.iterdir()), {image, info})
            self.assertIn("start_lba=2048 (0x800)\nsector_count=16384 (0x4000)", info.read_text())
            self.assertIn("sha256=" + hashlib.sha256(image.read_bytes()).hexdigest(), info.read_text())
            for index, command in enumerate(("set_inode_field /usr/sbin/g68-dsa-diag mode 0100644",
                                             "rm /etc/rc.d/S19g68-dsa-diag")):
                artifact.rename(build / f"previous-{index}")
                debug("set_inode_field /usr/sbin/g68-dsa-diag mode 0100755")
                debug(command)
                self.assertNotEqual(package().returncode, 0)

    def test_release_step_writes_outputs_to_github_output(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        step = re.search(
            r"(?m)^      - name: Generate release tag\n(?P<body>(?:^        .*\n|^\n)*)",
            workflow,
        )
        self.assertIsNotNone(step, "release tag step is missing")
        run = re.search(r"(?m)^        run: \|\n(?P<script>(?:^          .*\n|^\n)*)", step["body"])
        self.assertIsNotNone(run, "release tag run script is missing")
        script = "\n".join(
            line[10:] if line.startswith("          ") else ""
            for line in run["script"].splitlines()
        )
        script = script.replace("${{ env.BOARD }}", "NSY-G68-PLUS")
        script = script.replace("${{ github.output }}", "")

        (ROOT / ".tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="nsy release ", dir=ROOT / ".tmp") as temp:
            temp_path = Path(temp)
            output = temp_path / "github output file"
            result = subprocess.run(
                [shutil.which("bash"), "-c", script],
                cwd=ROOT,
                env=dict(os.environ, GITHUB_OUTPUT=str(output)),
                capture_output=True,
                text=True,
            )
            contents = output.read_text(encoding="utf-8") if output.exists() else ""

        self.assertEqual(result.returncode, 0, result.stderr)
        tag, name, status = contents.splitlines()
        self.assertRegex(tag, r"^release_tag=NSY-G68-PLUS-\d{4}\.\d{2}$")
        self.assertRegex(name, r"^release_name=NSY-G68-PLUS \d{4}\.\d{2}$")
        self.assertEqual(tag.removeprefix("release_tag=NSY-G68-PLUS-"), name.removeprefix("release_name=NSY-G68-PLUS "))
        self.assertEqual(status, "status=success")


if __name__ == "__main__":
    unittest.main()
