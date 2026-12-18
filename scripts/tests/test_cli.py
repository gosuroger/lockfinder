import logging

import pytest

import scrape_rooms
from lockfinder_rooms.scraper import ScrapeError


@pytest.mark.parametrize("option,value", [
    ("--delay", "nan"),
    ("--delay", "0.1"),
    ("--timeout", "0"),
    ("--max-retries", "-1"),
    ("--max-pages", "0"),
    ("--min-count-ratio", "nan"),
    ("--min-count-ratio", "0"),
    ("--min-count-ratio", "1.1"),
])
def test_invalid_limits_are_rejected_before_fetching(option, value):
    with pytest.raises(SystemExit) as exc:
        scrape_rooms.parse_args([option, value])
    assert exc.value.code == 2


def test_failure_returns_exit_code_1(monkeypatch, tmp_path, caplog):
    def failing_run(*args, **kwargs):
        raise ScrapeError("pobrano 3 pokoi, a serwis deklaruje 5")

    monkeypatch.setattr(scrape_rooms, "run", failing_run)
    with caplog.at_level(logging.ERROR):
        assert scrape_rooms.main(["--data-dir", str(tmp_path)]) == 1
    assert "poprzednia baza pozostaje bez zmian" in caplog.text


def test_settings_are_passed_from_arguments(monkeypatch, tmp_path):
    captured = {}

    def fake_run(data_dir, settings, *, dry_run):
        captured.update(data_dir=data_dir, settings=settings, dry_run=dry_run)
        raise ScrapeError("stop")

    monkeypatch.setattr(scrape_rooms, "run", fake_run)
    scrape_rooms.main(["--data-dir", str(tmp_path), "--delay", "2.5", "--max-pages", "7", "--dry-run"])
    assert captured["data_dir"] == tmp_path
    assert captured["settings"].delay_seconds == 2.5
    assert captured["settings"].max_ranking_pages == 7
    assert captured["dry_run"] is True
