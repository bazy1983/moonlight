from datetime import datetime, timezone

from moonlight.watchdog import ALERT, OFFLINE, OK, SETUP, Watchdog

H = 3600


class Env:
    def __init__(self, tmp_path):
        self.t = 0.0
        self.up = True
        self.seen = []
        self.path = tmp_path / "connectivity.json"

    def make(self, **kw):
        return Watchdog(lambda: self.up, self.path, self.seen.append, grace=180,
                        monotonic=lambda: self.t,
                        wall=lambda: datetime(2026, 10, 9, tzinfo=timezone.utc), **kw)

    def run(self, wd, seconds, step=60):
        end = self.t + seconds
        while self.t < end:
            self.t += step
            wd.check()


def test_escalates_offline_alert_setup(tmp_path):
    env = Env(tmp_path)
    wd = env.make()
    assert wd.check().level == OK
    env.up = False
    env.run(wd, 4 * H)
    assert wd.level == OFFLINE
    env.run(wd, 1 * H)
    assert wd.level == ALERT
    env.run(wd, 42 * H)
    assert wd.level == ALERT
    env.run(wd, 1 * H)
    assert wd.level == SETUP


def test_recovery_clears_alert(tmp_path):
    env = Env(tmp_path)
    wd = env.make()
    env.up = False
    wd.check()
    env.run(wd, 6 * H)
    assert wd.level == ALERT
    env.up = True
    env.run(wd, 60)
    assert wd.level == OK and wd.offline_seconds == 0
    assert wd.last_online == "2026-10-09T00:00:00+00:00"


def test_offline_time_survives_restart_with_grace(tmp_path):
    env = Env(tmp_path)
    wd = env.make(persist_every=300)
    env.up = False
    wd.check()
    env.run(wd, 6 * H)
    wd.stop()

    wd2 = env.make()
    assert wd2.offline_seconds >= 6 * H - 60
    assert wd2.check().level == OFFLINE        # Wi-Fi may still be coming up after boot
    env.run(wd2, 120)
    assert wd2.level == OFFLINE
    env.run(wd2, 120)
    assert wd2.level == ALERT                   # grace over, saved time counts


def test_quick_recovery_after_boot_never_alerts(tmp_path):
    env = Env(tmp_path)
    wd = env.make()
    env.up = False
    wd.check()
    env.run(wd, 50 * H)
    wd.stop()
    wd2 = env.make()
    env.run(wd2, 60)
    env.up = True
    env.run(wd2, 60)
    assert [s.level for s in env.seen[-2:]] == [OFFLINE, OK]


def test_callback_runs_every_check(tmp_path):
    env = Env(tmp_path)
    wd = env.make()
    env.run(wd, 300)
    assert len(env.seen) == 5 and all(s.online for s in env.seen)
