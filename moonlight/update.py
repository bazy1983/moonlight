"""Software updates from GitHub Releases ("Software update" on the settings page).

Check: ask GitHub for the latest release and compare its tag (v1.2.3) with our VERSION.
Install: download the release's source, then run its setup.sh as a separate systemd job
(`systemd-run`), because setup.sh restarts this service and would otherwise kill itself.
setup.sh keeps settings and Wi-Fi, exactly like running it again by hand.
Progress and errors: `journalctl -u moonlight-update`.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .http import USER_AGENT, get_json

log = logging.getLogger(__name__)

REPO = os.environ.get("MOONLIGHT_REPO", "bazy1983/moonlight")
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
UNIT = "moonlight-update"

IDLE, CHECKING, DOWNLOADING, INSTALLING, RESTARTING, ERROR = (
    "idle", "checking", "downloading", "installing", "restarting", "error")
BUSY = (CHECKING, DOWNLOADING, INSTALLING, RESTARTING)


def current_version() -> str:
    """VERSION is copied next to the package on install; in a checkout it's at the repo root."""
    here = Path(__file__).resolve().parent
    for path in (here / "VERSION", here.parent / "VERSION"):
        try:
            return path.read_text().strip()
        except OSError:
            pass
    return "0.0.0"


def parse_version(value: str) -> tuple:
    """'v1.2.3' -> (1, 2, 3). Anything unparseable sorts lowest."""
    parts = []
    for piece in value.strip().lstrip("vV").split("."):
        digits = ""
        for c in piece:
            if not c.isdigit():
                break
            digits += c
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


def _download(url: str, dest: Path, on_progress: Callable[[Optional[float]], None]) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            on_progress(done / total if total else None)


def _safe_extract(archive: Path, dest: Path) -> Path:
    """Extract a GitHub source tarball, refusing paths outside `dest`. Returns its top folder."""
    dest = dest.resolve()
    with tarfile.open(archive) as tar:
        members = []
        for m in tar.getmembers():
            target = (dest / m.name).resolve()
            if not (m.isfile() or m.isdir()) or (target != dest and dest not in target.parents):
                if m.issym() or m.islnk():
                    continue  # the project has no links; never follow one
                raise ValueError(f"unsafe path in update archive: {m.name}")
            members.append(m)
        extra = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}  # Python 3.12+
        tar.extractall(dest, members=members, **extra)
    tops = [p for p in dest.iterdir() if p.is_dir()]
    if len(tops) != 1:
        raise ValueError("unexpected update archive layout")
    return tops[0]


def _launch(setup_script: Path, strip: str) -> None:
    if sys.platform != "linux" or not shutil.which("systemd-run"):
        raise RuntimeError("Updates can only be installed on the lamp itself.")
    subprocess.run(["systemctl", "reset-failed", UNIT], capture_output=True)  # forget a failed earlier run
    subprocess.run(["systemd-run", "--unit", UNIT, "--description", "Moonlight software update", "--no-block",
                    "/bin/bash", str(setup_script), "--strip", strip], check=True, capture_output=True, timeout=30)


def _unit_failed() -> bool:
    try:
        out = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", UNIT],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return out == "failed"


class Updater:
    WATCH_SECONDS = 15 * 60  # setup.sh runs apt-get, which can take minutes on a Pi Zero

    def __init__(
        self,
        work_dir: Path,
        strip: str = "ws281x",
        fetch: Callable = get_json,
        download: Callable = _download,
        launch: Callable = _launch,
        unit_failed: Callable[[], bool] = _unit_failed,
        current: Optional[str] = None,
        spawn: Optional[Callable] = None,
        sleep: Callable[[float], None] = None,
    ):
        self.work_dir = work_dir
        self.strip = strip if strip in ("ws281x", "none") else "none"
        self.fetch = fetch
        self.download = download
        self.launch = launch
        self.unit_failed = unit_failed
        self.current = current or current_version()
        self.spawn = spawn or (lambda f: threading.Thread(target=f, daemon=True).start())
        self.sleep = sleep or threading.Event().wait
        self.state = IDLE
        self.error: Optional[str] = None
        self.progress: Optional[float] = None
        self.latest: Optional[str] = None
        self.notes: Optional[str] = None
        self.url: Optional[str] = None
        self.tarball: Optional[str] = None
        self.checked_at: Optional[str] = None
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self.latest is not None and parse_version(self.latest) > parse_version(self.current)

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "current": self.current,
                "latest": self.latest,
                "available": self.available,
                "state": self.state,
                "progress": self.progress,
                "error": self.error,
                "notes": self.notes,
                "url": self.url,
                "checked_at": self.checked_at,
            }

    # --- check ---------------------------------------------------------------

    def start_check(self) -> None:
        with self._lock:
            if self.state in BUSY:
                return
            self.state, self.error = CHECKING, None
        self.spawn(self.check)

    def check(self) -> None:
        try:
            data = self.fetch(LATEST_URL, None)
            tag = str(data["tag_name"])
            with self._lock:
                self.latest = tag.lstrip("vV")
                self.notes = (data.get("body") or "").strip() or None
                self.url = data.get("html_url")
                self.tarball = data.get("tarball_url")
                self.checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self.state = IDLE
            log.info("update check: running %s, latest %s", self.current, self.latest)
        except Exception as e:
            log.warning("update check failed: %s", e)
            msg = "No releases published yet." if "404" in str(e) else "Couldn't reach GitHub. Try again later."
            with self._lock:
                self.state, self.error = ERROR, msg

    # --- install -------------------------------------------------------------

    def start_install(self) -> None:
        with self._lock:
            if self.state in BUSY:
                raise ValueError("An update is already in progress.")
            if not self.available or not self.tarball:
                raise ValueError("No update available. Check for updates first.")
            self.state, self.error, self.progress = DOWNLOADING, None, 0.0
        self.spawn(self._install)

    def _set_progress(self, value: Optional[float]) -> None:
        with self._lock:
            self.progress = value

    def _install(self) -> None:
        try:
            if self.work_dir.exists():
                shutil.rmtree(self.work_dir)
            self.work_dir.mkdir(parents=True)
            archive = self.work_dir / "release.tar.gz"
            log.info("downloading update %s", self.latest)
            self.download(self.tarball, archive, self._set_progress)
            with self._lock:
                self.state, self.progress = INSTALLING, None
            src = _safe_extract(archive, self.work_dir / "src")
            setup = src / "setup.sh"
            if not setup.is_file() or not (src / "moonlight" / "__main__.py").is_file():
                raise ValueError("the release doesn't contain the lamp's installer")
            log.info("installing update %s with %s", self.latest, setup)
            self.launch(setup, self.strip)
            with self._lock:
                self.state = RESTARTING
        except Exception as e:
            log.exception("update failed")
            with self._lock:
                self.state = ERROR
                self.error = str(e) if isinstance(e, RuntimeError) else "The update couldn't be installed. Try again later."
            return
        # setup.sh restarts us when it's done; if we're still here after it failed, say so.
        waited = 0.0
        while waited < self.WATCH_SECONDS:
            self.sleep(5)
            waited += 5
            if self.unit_failed():
                with self._lock:
                    self.state = ERROR
                    self.error = "The update failed. Details: journalctl -u moonlight-update"
                return
