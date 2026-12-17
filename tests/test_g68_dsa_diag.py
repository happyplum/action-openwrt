"""Run the diagnostic service against an isolated network/LED sysfs tree."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "NSY-G68-PLUS/diagnostics/g68-dsa-diag.sh"


class G68Diagnostics(unittest.TestCase):
    def setUp(self):
        (ROOT / ".tmp").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / ".tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.net = self.root / "net"
        for name in ("eth0", "eth1", "br-lan", "lan1", "lan2", "lan3", "lan4", "wan"):
            path = self.net / name
            (path / "device").mkdir(parents=True)
            (path / "carrier").write_text("0\n")
            (path / "iflink").write_text("2\n")
            if name.startswith("eth"):
                (path / "ifindex").write_text("2\n" if name == "eth0" else "3\n")
            elif name != "br-lan":
                (path / "uevent").write_text("DEVTYPE=dsa\n")
                (path / "device/driver").symlink_to("/mock/rtl8365mb-mdio")
                if name.startswith("lan"):
                    (path / "master").symlink_to("../br-lan")
        (self.root / "led").mkdir()
        (self.root / "led/brightness").write_text("1\n")
        (self.root / "led/trigger").write_text("[none] timer\n")
        commands = {
            "ip": "echo '7: br-lan inet 192.168.7.1/24'",
            "uci": "echo wan",
            "dmesg": "echo 'rtl8365mb-mdio 00:11:22:33:44:55'; echo unrelated",
            "sleep": "echo $1 >> ticks",
            "sync": ":",
        }
        for name, body in commands.items():
            cmd = self.root / name
            cmd.write_text("#!/bin/sh\n" + body + "\n")
            cmd.chmod(0o755)
        source = (SCRIPT.read_text().replace("/sys/class/net", "./net")
                  .replace("/sys/class/leds/led-power", "./led")
                  .replace("/root/g68-dsa.txt", "./report")
                  .replace("/tmp/", "./"))
        (self.root / "check.sh").write_text(source)

    def run_diag(self, *args):
        return subprocess.run(["sh", "check.sh", *args], cwd=self.root,
                              env=dict(os.environ, PATH=f"{self.root}:/usr/bin:/bin"),
                              capture_output=True, text=True, timeout=10, check=True).stdout

    def test_boot_report_and_led_without_wan_cable(self):
        (self.net / "lan3/carrier").write_text("1\n")
        self.run_diag("--boot")
        report = (self.root / "report").read_text()
        for stage in ("early", "ready"):
            self.assertIn(f"stage={stage}", report)
        self.assertEqual(report.count("flashes=4"), 2)
        self.assertIn("dsa_ports=5 lan_in_bridge=4 lan_links=1", report)
        self.assertIn("rtl8365mb-mdio [mac]", report)
        self.assertNotIn("00:11:22:33:44:55", report)
        self.assertNotIn("unrelated", report)
        self.assertEqual((self.root / "led/brightness").read_text(), "1\n")
        ticks = (self.root / "ticks").read_text().splitlines()
        self.assertEqual(ticks, ["60"] + (["4"] + ["1"] * 8) * 12)

    def test_no_carrier_and_misconfigured_bridge_are_distinct(self):
        self.assertIn("flashes=3", self.run_diag())
        (self.net / "lan1/master").unlink()
        self.assertIn("flashes=2", self.run_diag())
        self.assertFalse((self.root / "report").exists())

    def test_driver_error_takes_priority_over_carrier(self):
        (self.net / "lan1/carrier").write_text("1\n")
        for error in ("port 0 blocked until switch reset", "failed to configure SGMII mode on port 6"):
            (self.root / "dmesg").write_text(f"#!/bin/sh\necho '{error}'\n")
            self.assertIn("flashes=5 driver_fault=yes", self.run_diag())

    def test_names_alone_do_not_prove_dsa(self):
        for file, bad in (("uevent", "DEVTYPE=vlan"), ("iflink", "9")):
            path = self.net / "lan1" / file
            original = path.read_text()
            path.write_text(bad)
            self.assertIn("flashes=1", self.run_diag())
            path.write_text(original)
        (self.net / "wan/device/driver").unlink()
        self.assertIn("dsa_ports=4", self.run_diag())
        (self.net / "wan").rename(self.net / "other")
        self.assertIn("wan missing", self.run_diag())
