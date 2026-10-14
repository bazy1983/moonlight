import subprocess

import pytest

from moonlight.network import ConnectError
from moonlight.nm import HOME, HOTSPOT, PENDING, NMNetwork, friendly_error, split_terse


def done(rc=0, out="", err=""):
    return subprocess.CompletedProcess([], rc, out, err)


class FakeNM:
    """Just enough nmcli to exercise NMNetwork."""

    def __init__(self):
        self.cons = {"netplan-wlan0-Home": "infrastructure", "netplan-eth0": None}  # name -> wifi mode / None
        self.active = "netplan-wlan0-Home"
        self.air = {"Home": ("WPA2", 80, "secret123"), "Cafe:Guest": ("", 40, ""), "moonlight-wifi": ("", 99, "")}
        self.calls = []
        self.scan_fails = False

    def __call__(self, args, timeout):
        a = list(args)[1:]
        self.calls.append(a)
        if a[:2] == ["--wait", a[1]] and a[0] == "--wait":
            a = a[2:]
        if a[:5] == ["-t", "-f", "NAME,TYPE", "con", "show"]:
            rows = [f"{n}:{'802-11-wireless' if m else '802-3-ethernet'}" for n, m in self.cons.items()]
            return done(out="\n".join(rows))
        if a[:2] == ["-g", "802-11-wireless.mode"]:
            return done(out=(self.cons.get(a[4]) or "") + "\n")
        if a[:4] == ["-t", "-f", "SSID,SIGNAL,SECURITY", "dev"]:
            if self.scan_fails and "yes" in a:
                return done(1, err="Error: Scanning not allowed while in AP mode")
            rows = [f"{s.replace(':', chr(92) + ':')}:{sig}:{sec}" for s, (sec, sig, _) in self.air.items()]
            return done(out="\n".join(rows))
        if a[:2] == ["con", "show"]:
            return done(0 if a[2] in self.cons else 10)
        if a[:2] == ["con", "add"]:
            self.cons[a[a.index("con-name") + 1]] = "ap"
            return done()
        if a[:2] == ["con", "modify"]:
            if "con-name" in a:
                self.cons[a[a.index("con-name") + 1]] = self.cons.pop(a[2])
            return done()
        if a[:2] == ["con", "up"]:
            if a[2] not in self.cons:
                return done(10, err="unknown connection")
            self.active = a[2]
            return done()
        if a[:2] == ["con", "down"]:
            self.active = None
            return done()
        if a[:2] == ["con", "delete"]:
            return done(0 if self.cons.pop(a[2], "x") != "x" else 10)
        if a[:3] == ["dev", "wifi", "connect"]:
            ssid = a[3]
            pw = a[a.index("password") + 1] if "password" in a else ""
            if ssid not in self.air:
                return done(10, err="Error: No network with SSID 'x' found.")
            if self.air[ssid][2] != pw:
                return done(4, err="Error: Connection activation failed: Secrets were required, but not provided.")
            self.cons[a[a.index("name") + 1]] = "infrastructure"
            self.active = a[a.index("name") + 1]
            return done()
        raise AssertionError(f"unexpected nmcli {a}")


@pytest.fixture
def nm(tmp_path):
    fake = FakeNM()
    return fake, NMNetwork(run=fake, dnsmasq_dir=tmp_path / "dnsmasq")


def test_split_terse_handles_escaped_colons():
    assert split_terse(r"Cafe\:Guest:40:") == ["Cafe:Guest", "40", ""]
    assert split_terse(r"a\\b:1") == ["a\\b", "1"]


def test_saved_profiles_ignore_ethernet_and_hotspot(nm):
    fake, net = nm
    fake.cons[HOTSPOT] = "ap"
    assert net.saved_profiles() == ["netplan-wlan0-Home"]
    assert net.has_saved_wifi()


def test_scan_dedupes_sorts_and_hides_own_hotspot(nm):
    fake, net = nm
    assert net.scan() == [
        {"ssid": "Home", "signal": 80, "secure": True},
        {"ssid": "Cafe:Guest", "signal": 40, "secure": False},
    ]


def test_scan_falls_back_to_cache_in_ap_mode(nm):
    fake, net = nm
    fake.scan_fails = True
    assert [n["ssid"] for n in net.scan()] == ["Home", "Cafe:Guest"]


def test_hotspot_profile_and_captive_dns(nm, tmp_path):
    fake, net = nm
    net.start_hotspot()
    assert fake.cons[HOTSPOT] == "ap" and fake.active == HOTSPOT
    add = next(c for c in fake.calls if c[:2] == ["con", "add"])
    assert add[add.index("connection.autoconnect") + 1] == "no"
    assert add[add.index("ipv4.method") + 1] == "shared"
    conf = (tmp_path / "dnsmasq" / "moonlight.conf").read_text()
    assert "address=/#/10.42.0.1" in conf and "dhcp-option=114" in conf
    net.stop_hotspot()
    net.start_hotspot()  # second time: modify, not add
    assert sum(c[:2] == ["con", "add"] for c in fake.calls) == 1


def test_connect_replaces_saved_networks(nm):
    fake, net = nm
    net.connect("Home", "secret123", 30)
    assert HOME in fake.cons and "netplan-wlan0-Home" not in fake.cons and PENDING not in fake.cons
    assert net.saved_profiles() == [HOME]


def test_wrong_password_keeps_old_network(nm):
    fake, net = nm
    with pytest.raises(ConnectError, match="password is wrong"):
        net.connect("Home", "badpassword", 30)
    assert "netplan-wlan0-Home" in fake.cons and PENDING not in fake.cons


def test_unknown_network_tries_hidden(nm):
    fake, net = nm
    with pytest.raises(ConnectError):
        net.connect("Secret", "password1", 30)
    connect = next(c for c in fake.calls if "connect" in c)
    assert connect[-2:] == ["hidden", "yes"]


def test_open_network_has_no_password_arg(nm):
    fake, net = nm
    net.connect("Cafe:Guest", "", 30)
    connect = next(c for c in fake.calls if "connect" in c)
    assert "password" not in connect


def test_try_saved_and_forget(nm):
    fake, net = nm
    fake.active = None
    assert net.try_saved(30) and fake.active == "netplan-wlan0-Home"
    net.forget()
    assert not net.has_saved_wifi() and "netplan-eth0" in fake.cons
    assert net.try_saved(30) is False


def test_friendly_errors():
    assert "wrong" in friendly_error("X", "802-11-wireless-security.psk: property is invalid")
    assert "find" in friendly_error("X", "Error: No network with SSID 'X' found.")
    assert "too long" in friendly_error("X", "timeout")
