from datetime import date

import pytest

from conftest import ROOT
from fetch import load_config


def test_project_config_loads():
    cfg = load_config(ROOT / "config.yaml")
    assert cfg["channels"] == ["suqalmushir", "lydollar", "dollar_ly"]
    assert cfg["base_urls"] == ["https://t.me/s/", "https://telegram.me/s/"]
    assert cfg["request_delay_seconds"] == 1.5
    assert cfg["timezone"] == "Africa/Tripoli"
    assert cfg["backfill_since"] == date(2023, 1, 1)
    assert cfg["max_pages"] == 2000
    assert cfg["catchup_max_pages"] == 100


@pytest.mark.parametrize(
    "extra",
    [
        "backfill_since: 2023-13-40\n",
        "backfill_since: yesterday\n",
        "max_pages: 0\n",
        "max_pages: true\n",
        "catchup_max_pages: -1\n",
        "catchup_max_pages: 10.5\n",
    ],
)
def test_bad_backfill_settings_are_rejected(tmp_path, extra):
    p = tmp_path / "c.yaml"
    p.write_text('channels: [lydollar]\nbase_urls: ["https://t.me/s/"]\n' + extra, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)


def test_channel_names_are_lowercased(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text('channels: [LyDollar]\nbase_urls: ["https://t.me/s/"]\n', encoding="utf-8")
    assert load_config(p)["channels"] == ["lydollar"]


@pytest.mark.parametrize(
    "body",
    [
        'channels: ["../etc"]\nbase_urls: ["https://t.me/s/"]\n',
        'channels: [lydollar]\nbase_urls: ["http://t.me/s/"]\n',
        'channels: []\nbase_urls: ["https://t.me/s/"]\n',
    ],
)
def test_bad_config_is_rejected(tmp_path, body):
    p = tmp_path / "c.yaml"
    p.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)
