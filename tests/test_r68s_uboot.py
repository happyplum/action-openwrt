import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "R68S/diy-part2.sh"


class R68SUbootTests(unittest.TestCase):
    def test_only_r68s_stages_combined_image(self) -> None:
        script = SCRIPT.read_text(encoding="utf-8")
        start = script.index("\n", script.index("Other ends"))
        edit = script[start:script.index('bash "$(dirname', start)]
        default = "  $(U-Boot/rk3568/Default)\n"
        target = "define U-Boot/fastrhino-r68s-rk3568\n"
        fixture = (
            f"define U-Boot/fastrhino-r66s-rk3568\n{default}endef\n"
            f"{target}{default}  NAME:=FastRhino R68S\nendef\n"
            f"define U-Boot/nanopi-r5s-rk3568\n{default}  UBOOT_IMAGE:=other.bin\nendef\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            makefile = Path(temp) / "package/boot/uboot-rockchip/Makefile"
            makefile.parent.mkdir(parents=True)
            makefile.write_text(fixture, encoding="utf-8")
            command = ["bash", "-c", edit]
            for _ in range(2):
                subprocess.run(command, cwd=temp, check=True, timeout=5)
                before, block = makefile.read_text(encoding="utf-8").split(target)
                body, after = block.split("endef", 1)
                image = "  UBOOT_IMAGE:=u-boot-rockchip.bin\n"
                self.assertIn(image, body[len(default):])
                self.assertEqual(before + target + body.replace(image, "", 1) + "endef" + after, fixture)

            makefile.write_text(fixture.replace(target, ""), encoding="utf-8")
            result = subprocess.run(command, cwd=temp, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
