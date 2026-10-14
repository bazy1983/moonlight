"""NetworkManager Wi-Fi backend (Raspberry Pi OS Bookworm/Trixie). Needs root.

Profiles we own:
  moonlight-hotspot  open AP "moonlight-wifi" at 10.42.0.1, autoconnect off (a reboot always
                     falls back to the home network)
  moonlight-home     the user's network after setup (replaces any other saved Wi-Fi profile)
  moonlight-pending  temporary, while trying new credentials
"""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
from typing import Callable, List, Sequence

from .network import HOTSPOT_SSID, ConnectError, Network

log = logging.getLogger(__name__)

HOTSPOT = "moonlight-hotspot"
HOME = "moonlight-home"
PENDING = "moonlight-pending"
HOTSPOT_IP = "10.42.0.1"

# NetworkManager's dnsmasq (used for ipv4.method=shared) reads this directory.
DNSMASQ_DIR = Path("/etc/NetworkManager/dnsmasq-shared.d")
DNSMASQ_CONF = f"""# Written by moonlight. Captive portal while the setup hotspot is running:
# every DNS name resolves to the lamp, and DHCP announces the portal (RFC 8910).
address=/#/{HOTSPOT_IP}
dhcp-option=114,http://{HOTSPOT_IP}/
"""

Runner = Callable[[Sequence[str], float], subprocess.CompletedProcess]


def _run(args: Sequence[str], timeout: float) -> subprocess.CompletedProcess:
    env = dict(os.environ, LC_ALL="C", LANG="C")  # stable, parseable messages
    try:
        return subprocess.run(list(args), capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "timeout")


def split_terse(line: str) -> List[str]:
    """Split an `nmcli -t` line on unescaped ':' (SSIDs may contain ':' and '\\')."""
    fields, cur, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if c == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    fields.append("".join(cur))
    return fields


def friendly_error(ssid: str, stderr: str) -> str:
    s = stderr.lower()
    if "secrets were required" in s or "psk: property is invalid" in s or "802-1x" in s:
        return f"Couldn't join “{ssid}”: the password is wrong."
    if "no network with ssid" in s:
        return f"Couldn't find “{ssid}”. Move the lamp closer to the router and try again."
    if "timeout" in s or "timed out" in s:
        return f"Joining “{ssid}” took too long. Check the password and try again."
    return f"Couldn't join “{ssid}”. Check the password and try again."


class NMNetwork(Network):
    def __init__(self, ifname: str = "wlan0", run: Runner = _run, dnsmasq_dir: Path = DNSMASQ_DIR):
        self.ifname = ifname
        self.run = run
        self.dnsmasq_dir = dnsmasq_dir

    def _nmcli(self, *args: str, timeout: float = 30, check: bool = True) -> subprocess.CompletedProcess:
        res = self.run(["nmcli", *args], timeout)
        if check and res.returncode != 0:
            raise RuntimeError(f"nmcli {' '.join(args[:3])}… failed: {res.stderr.strip()}")
        return res

    # --- saved networks -----------------------------------------------------

    def saved_profiles(self) -> List[str]:
        """Client (non-AP) Wi-Fi profiles, ours or pre-existing (e.g. from Raspberry Pi Imager)."""
        out = self._nmcli("-t", "-f", "NAME,TYPE", "con", "show").stdout
        names = []
        for line in out.splitlines():
            parts = split_terse(line)
            if len(parts) < 2 or parts[1] != "802-11-wireless" or parts[0] in (HOTSPOT, PENDING):
                continue
            mode = self._nmcli("-g", "802-11-wireless.mode", "con", "show", parts[0], check=False).stdout.strip()
            if mode in ("", "infrastructure"):
                names.append(parts[0])
        return names

    def has_saved_wifi(self) -> bool:
        return bool(self.saved_profiles())

    def forget(self) -> None:
        for name in self.saved_profiles():
            log.info("forgetting Wi-Fi profile %s", name)
            self._nmcli("con", "delete", name, check=False)

    def try_saved(self, timeout: float) -> bool:
        for name in self.saved_profiles():
            res = self._nmcli("--wait", str(int(timeout)), "con", "up", name, timeout=timeout + 10, check=False)
            if res.returncode == 0:
                return True
            log.info("saved network %s not available: %s", name, res.stderr.strip())
        return False

    # --- scanning -----------------------------------------------------------

    def scan(self) -> List[dict]:
        res = self._nmcli("-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list",
                          "ifname", self.ifname, "--rescan", "yes", timeout=45, check=False)
        if res.returncode != 0:  # e.g. scanning refused in AP mode: use NM's cached list
            res = self._nmcli("-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list",
                              "ifname", self.ifname, "--rescan", "no", check=False)
        best = {}
        for line in res.stdout.splitlines():
            parts = split_terse(line)
            if len(parts) < 3 or not parts[0] or parts[0] == HOTSPOT_SSID:
                continue
            ssid, security = parts[0], parts[2].strip()
            try:
                signal = int(parts[1])
            except ValueError:
                signal = 0
            if ssid not in best or signal > best[ssid]["signal"]:
                best[ssid] = {"ssid": ssid, "signal": signal, "secure": security not in ("", "--")}
        return sorted(best.values(), key=lambda n: -n["signal"])

    # --- hotspot ------------------------------------------------------------

    def _ensure_hotspot_profile(self) -> None:
        try:
            self.dnsmasq_dir.mkdir(parents=True, exist_ok=True)
            conf = self.dnsmasq_dir / "moonlight.conf"
            if not conf.exists() or conf.read_text() != DNSMASQ_CONF:
                conf.write_text(DNSMASQ_CONF)
        except OSError as e:
            log.warning("captive portal DNS not configured: %s", e)
        settings = [
            "connection.autoconnect", "no",
            "802-11-wireless.ssid", HOTSPOT_SSID,
            "802-11-wireless.mode", "ap",
            "802-11-wireless.band", "bg",
            "802-11-wireless.channel", "6",
            "ipv4.method", "shared",
            "ipv4.addresses", f"{HOTSPOT_IP}/24",
            "ipv6.method", "disabled",
        ]
        exists = self._nmcli("con", "show", HOTSPOT, check=False).returncode == 0
        if exists:
            self._nmcli("con", "modify", HOTSPOT, *settings)
        else:
            self._nmcli("con", "add", "type", "wifi", "ifname", self.ifname, "con-name", HOTSPOT, *settings)

    def start_hotspot(self) -> None:
        self._ensure_hotspot_profile()
        self._nmcli("--wait", "30", "con", "up", HOTSPOT, timeout=45)
        log.info("hotspot %s up at %s", HOTSPOT_SSID, HOTSPOT_IP)

    def stop_hotspot(self) -> None:
        self._nmcli("con", "down", HOTSPOT, check=False)

    # --- joining a new network ---------------------------------------------

    def connect(self, ssid: str, password: str, timeout: float) -> None:
        self._nmcli("con", "delete", PENDING, check=False)
        visible = any(n["ssid"] == ssid for n in self.scan())
        args = ["--wait", str(int(timeout)), "dev", "wifi", "connect", ssid,
                "ifname", self.ifname, "name", PENDING]
        if password:
            args += ["password", password]
        if not visible:
            args += ["hidden", "yes"]
        res = self._nmcli(*args, timeout=timeout + 15, check=False)
        if res.returncode != 0:
            log.warning("joining %r failed: %s", ssid, res.stderr.strip())
            self._nmcli("con", "delete", PENDING, check=False)
            raise ConnectError(friendly_error(ssid, res.stderr))
        # Joined: this becomes the only saved network.
        for name in self.saved_profiles():
            self._nmcli("con", "delete", name, check=False)
        self._nmcli("con", "modify", PENDING, "con-name", HOME,
                    "connection.autoconnect", "yes", "connection.autoconnect-priority", "10")
        log.info("joined %r; saved as %s", ssid, HOME)
