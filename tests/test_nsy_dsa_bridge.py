"""Exercise the 6.12 DSA cleanup and bridge-join rollback in the board patch."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "NSY-G68-PLUS/userpatches/target/linux/rockchip/patches-6.12/863-net-dsa-bridge-rollback.patch"


class DsaBridgeTests(unittest.TestCase):
    def test_failed_join_restores_standalone_attributes(self):
        lines = PATCH.read_text().splitlines()
        code = "\n".join(line[1:] for line in lines
                         if line.startswith((" ", "+")) and not line.startswith("+++"))
        start = code.index("static void dsa_port_switchdev_unsync_attrs(")
        cleanup = code[start:code.index("\n}", start) + 2]
        start = code.index("struct net_device *dev = dp->user;")
        declarations = code[start:code.index("int err;", start) + len("int err;")]
        start = code.index("err = dsa_port_switchdev_sync_attrs(")
        rollback = code[start:code.index("\n}", start)]
        self.assertIn("dsa_port_switchdev_unsync_attrs(dp, info.bridge, BR_STATE_FORWARDING);", code)

        source = (ROOT / "tests/fixtures/nsy_dsa_bridge.c").read_text()
        source = source.replace("/* CLEANUP */", cleanup)
        source = source.replace("/* DECLARATIONS */", declarations)
        source = source.replace("/* ROLLBACK */", rollback)
        (ROOT / ".tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as temp:
            binary = Path(temp) / "bridge"
            subprocess.run(["gcc", "-x", "c", "-O2", "-Werror", "-", "-o", str(binary)],
                           input=source, text=True, check=True)
            subprocess.run([str(binary)], cwd=temp, check=True)
