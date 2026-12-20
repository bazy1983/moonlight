import io
import json
import tarfile
import threading
import urllib.error
import urllib.request

import pytest

from moonlight import update
from moonlight.update import Updater, parse_version


def release(tag="v0.3.0"):
    return {"tag_name": tag, "body": "Brighter moon.", "html_url": "https://github.com/x/y/releases/tag/" + tag,
            "tarball_url": "https://api.github.com/repos/x/y/tarball/" + tag}


def make_tarball(path, files):
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


GOOD = {"x-y-abc123/setup.sh": b"#!/bin/bash\n", "x-y-abc123/moonlight/__main__.py": b"", "x-y-abc123/VERSION": b"0.3.0\n"}


def make_updater(tmp_path, files=GOOD, current="0.2.0", fetch=None, launched=None, failed=lambda: False):
    def download(url, dest, on_progress):
        make_tarball(dest, files)
        on_progress(1.0)

    def launch(script, strip):
        launched.append((script, strip))

    return Updater(tmp_path / "update", strip="ws281x", fetch=fetch or (lambda url, params: release()),
                   download=download, launch=launch, unit_failed=failed, current=current,
                   spawn=lambda f: f(), sleep=lambda s: None)


def test_parse_version():
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert parse_version("0.10.0") > parse_version("0.9.9")
    assert parse_version("1.2.0-beta") == (1, 2, 0)
    assert parse_version("nonsense") == (0,)


def test_current_version_comes_from_the_repo_file():
    assert update.current_version() == (update.Path(__file__).parent.parent / "VERSION").read_text().strip()


def test_check_finds_newer_release(tmp_path):
    u = make_updater(tmp_path)
    u.start_check()
    st = u.status()
    assert st["state"] == "idle" and st["latest"] == "0.3.0" and st["available"] is True
    assert st["notes"] == "Brighter moon." and st["checked_at"]


def test_check_up_to_date(tmp_path):
    u = make_updater(tmp_path, current="0.3.0")
    u.check()
    assert u.status()["available"] is False


def test_check_without_releases(tmp_path):
    def fetch(url, params):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    u = make_updater(tmp_path, fetch=fetch)
    u.check()
    assert u.status()["state"] == "error" and "No releases" in u.status()["error"]


def test_install_runs_setup_from_the_release(tmp_path):
    launched = []
    u = make_updater(tmp_path, launched=launched)
    u.check()
    u.start_install()
    assert u.status()["state"] == "restarting"
    script, strip = launched[0]
    assert script.name == "setup.sh" and script.parent.name == "x-y-abc123" and strip == "ws281x"


def test_install_needs_an_available_update(tmp_path):
    u = make_updater(tmp_path, current="0.3.0", launched=[])
    u.check()
    with pytest.raises(ValueError):
        u.start_install()


def test_install_rejects_unsafe_archive(tmp_path):
    launched = []
    u = make_updater(tmp_path, files={"../evil.sh": b"rm -rf /"}, launched=launched)
    u.check()
    u.start_install()
    assert u.status()["state"] == "error" and not launched
    assert not (tmp_path / "update" / "evil.sh").exists() and not (tmp_path / "evil.sh").exists()


def test_install_rejects_archive_without_installer(tmp_path):
    launched = []
    u = make_updater(tmp_path, files={"x-y/README.md": b"hi"}, launched=launched)
    u.check()
    u.start_install()
    assert u.status()["state"] == "error" and not launched


def test_failed_setup_is_reported(tmp_path):
    u = make_updater(tmp_path, launched=[], failed=lambda: True)
    u.check()
    u.start_install()
    assert u.status()["state"] == "error" and "journalctl" in u.status()["error"]


def test_strip_kind_is_one_setup_accepts():
    assert Updater(None, strip="terminal").strip == "none"


def test_web_endpoints(tmp_path):
    from moonlight.animator import Animator
    from moonlight.config import SettingsStore
    from moonlight.lamp import Lamp
    from moonlight.strip import NullStrip
    from moonlight.web import make_server

    store = SettingsStore(tmp_path / "config.json")
    lamp = Lamp(store, Animator(NullStrip(3)), lambda s: NullStrip(s.led_count))
    u = make_updater(tmp_path, launched=[])
    server = make_server(lamp, "127.0.0.1", 0, updater=u)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        assert call("/api/update")[1]["current"] == "0.2.0"
        assert call("/api/update/install", {})[0] == 400  # nothing checked yet
        code, st = call("/api/update/check", {})
        assert code == 202 and st["available"] is True
        code, st = call("/api/update/install", {})
        assert code == 202 and st["state"] == "restarting"
    finally:
        server.shutdown()
