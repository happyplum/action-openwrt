import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
ACTION = ROOT / ".github/actions/openwrt-cache/action.yml"


class BuildCacheTests(unittest.TestCase):
    FIRMWARE = {
        "NN6000": ["firmware-squashfs-sysupgrade.bin"],
        "r68s": ["firmware-lunzn_fastrhino-r68s-ext4-sysupgrade.img.gz",
                 "firmware-lunzn_fastrhino-r68s-f2fs-sysupgrade.img.gz"],
        "SystemReady": ["firmware-rootfs.tar.gz"],
    }

    def cache_steps(self):
        steps = yaml.safe_load(ACTION.read_text())["runs"]["steps"]
        return {step["name"]: step for step in steps if str(step.get("uses", "")).startswith("actions/cache")}

    def test_download_cache_archives_children_and_skips_old_seeds(self):
        options = self.cache_steps()["Restore source downloads"]["with"]
        self.assertEqual(options["path"].splitlines(), [
            "/builder/openwrt/dl/*", "!/builder/openwrt/dl/go-mod-cache",
        ])
        for key in [options["key"], *options["restore-keys"].splitlines()]:
            self.assertTrue(key.startswith("dl-v3-"), key)

    def test_download_preserves_small_module_sources_and_archives(self):
        for board in (*self.FIRMWARE, "NSY-G68-PLUS"):
            workflow = WORKFLOWS / f"build-openwrt-{board}.yml"
            steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["build"]["steps"]
            download = next(step["run"] for step in steps if step.get("name") == "Download package")
            with self.subTest(board=board), tempfile.TemporaryDirectory() as temp:
                build = Path(temp)
                source = build / "dl/go-mod-cache/example.org/lib@v1.0.0/common/debug/debug.go"
                source.parent.mkdir(parents=True)
                source.write_text("package debug\n")
                archive = build / "dl/small.tar.gz"
                (build / "Makefile").write_text("download:\n\ttar -czf dl/small.tar.gz Makefile\n")
                subprocess.run(["bash", "-ec", download], cwd=build, check=True)
                self.assertTrue(source.is_file())
                self.assertTrue(archive.is_file())

    def test_cleanup_keeps_post_job_cache_contents(self):
        self.assertEqual(self.cache_steps()["Restore compiler results"]["with"]["path"],
                         "/builder/openwrt/.ccache")
        cache_paths = [".ccache", "dl"]
        for board, images in self.FIRMWARE.items():
            workflow = (WORKFLOWS / f"build-openwrt-{board}.yml").read_text(encoding="utf-8")
            self.assertNotRegex(workflow, r"ln -s[^\n]*\.ccache")
            # The runner VM is discarded after the job, so nothing may delete build
            # directories before the post-job cache save reads them.
            self.assertNotRegex(workflow, r"ls -A \|[^\n]*rm -rf")
            clean = next(step for step in re.findall(r"run: \|\n((?:          .*(?:\n|$))+)", workflow)
                         if "FIRMWARE=" in step)
            with self.subTest(board=board), tempfile.TemporaryDirectory() as temp:
                job = Path(temp)
                build = job / "openwrt"
                for path in [*cache_paths, "build_dir"]:
                    (build / path).mkdir(parents=True)
                    (build / path / "entry").write_bytes(b"data")
                target = "rockchip/armv8" if board == "r68s" else "target/subtarget"
                output = build / "bin/targets" / target
                output.mkdir(parents=True)
                for image in images:
                    (output / image).write_bytes(b"firmware")
                github_env, github_output = job / "env", job / "output"
                script = clean.replace("${{ github.env }}", str(github_env)) \
                                .replace("${{ github.output }}", str(github_output))
                subprocess.run(["bash", "-ec", script], cwd=job, check=True)
                for path in [*cache_paths, "build_dir"]:
                    self.assertTrue((build / path / "entry").is_file(), path)
                released = [p.name for p in (build / "output").iterdir()]
                self.assertEqual(len(released), len(images), released)
                for image in images:
                    self.assertTrue(any(name.endswith(image) for name in released), released)
                self.assertIn(f"FIRMWARE={build / 'output'}", github_env.read_text())

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("ccache", "gcc", "make", "tar")),
                         "requires ccache and the native build tools")
    def test_archived_compiler_output_is_reused_in_next_build(self):
        with tempfile.TemporaryDirectory() as temp:
            build = Path(temp)
            cache = build / ".ccache"
            (build / "dl").mkdir()
            binaries = build / "staging_dir/host/bin"
            binaries.mkdir(parents=True)
            (binaries / "ccache").symlink_to(shutil.which("ccache"))
            (build / "unit.c").write_text("int answer(void) { return 42; }\n")
            (build / "Makefile").write_text("all:\n\tccache gcc -c unit.c -o unit.o\n")
            env = dict(os.environ, CCACHE_DIR=str(cache), CCACHE_COMPILERCHECK="content",
                       CCACHE_STATSLOG=str(build / "stats"), RUNNER_TEMP=temp,
                       GITHUB_STEP_SUMMARY=str(build / "summary"))
            compile_cmd = ["bash", str(ROOT / ".github/scripts/compile-openwrt.sh"), "2"]
            subprocess.run(compile_cmd, cwd=build, env=env, check=True)
            self.assertIn("cache_miss", (build / "stats").read_text())
            subprocess.run(["tar", "-cf", "cache.tar", ".ccache"], cwd=build, check=True)
            shutil.rmtree(cache)
            (build / "unit.o").unlink()
            (build / "stats").unlink()
            subprocess.run(["tar", "-xf", "cache.tar"], cwd=build, check=True)
            subprocess.run(compile_cmd, cwd=build, env=env, check=True)
            self.assertRegex((build / "stats").read_text(), r"(direct|preprocessed)_cache_hit")


if __name__ == "__main__":
    unittest.main()
