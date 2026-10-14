import pytest

from moonlight import config


def test_missing_file_gives_defaults(tmp_path):
    s = config.load(tmp_path / "nope.json")
    assert s.led_count == 30
    assert s.color_temp_k == 4000


def test_roundtrip_and_unknown_keys_ignored(tmp_path):
    path = tmp_path / "config.json"
    config.save(config.Settings(led_count=60, color_hex="#00ff00"), path)
    path.write_text(path.read_text().replace("{", '{"legacy": 1,', 1))
    s = config.load(path)
    assert s.led_count == 60
    assert s.moon_color() == (0, 255, 0)


def test_default_color_is_4000k():
    assert config.Settings().moon_color() == (255, 206, 166)


def test_rejects_bad_values(tmp_path):
    with pytest.raises(ValueError):
        config.save(config.Settings(led_count=0), tmp_path / "c.json")
    with pytest.raises(ValueError):
        config.save(config.Settings(brightness=2), tmp_path / "c.json")
