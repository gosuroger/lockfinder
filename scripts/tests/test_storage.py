import json
import os

import pytest

from lockfinder_rooms import storage
from lockfinder_rooms.models import Room, RoomsMeta
from lockfinder_rooms.storage import META_FILE, ROOMS_FILE, StorageError, load_rooms, write_database


def sample_rooms() -> list[Room]:
    return [
        Room(id=1, name="Zażółć gęślą jaźń", listPosition=1, rankingPosition=1, url="https://lock.me/pl/poland/a/escape-room/b/1-c"),
        Room(id=2, name="Drugi", listPosition=2, url="https://lock.me/pl/poland/a/escape-room/b/2-d"),
    ]


def sample_meta(count: int = 2) -> RoomsMeta:
    return RoomsMeta(
        schemaVersion=1, lastSuccessfulUpdate="2026-12-17T00:00:00Z", source="https://lock.me/pl/poland/ranking-escape-room",
        roomsCount=count, declaredCount=count, pagesCount=1, complete=True, completeness={}, missingData={}, warnings=[],
    )


def test_write_and_load_round_trip(tmp_path):
    write_database(tmp_path, sample_rooms(), sample_meta())
    text = (tmp_path / ROOMS_FILE).read_text(encoding="utf-8")
    assert "Zażółć gęślą jaźń" in text
    assert text.endswith("\n")
    assert [r.id for r in load_rooms(tmp_path / ROOMS_FILE)] == [1, 2]
    assert json.loads((tmp_path / META_FILE).read_text(encoding="utf-8"))["roomsCount"] == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == [META_FILE, ROOMS_FILE]


def test_failed_replace_keeps_previous_database(tmp_path, monkeypatch):
    write_database(tmp_path, sample_rooms(), sample_meta())
    before = (tmp_path / ROOMS_FILE).read_bytes()

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(storage.os, "replace", broken_replace)
    with pytest.raises(StorageError):
        write_database(tmp_path, sample_rooms()[:1], sample_meta(1))
    assert (tmp_path / ROOMS_FILE).read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("existing", [False, True])
def test_failed_second_replace_rolls_back_first_file(tmp_path, monkeypatch, existing):
    if existing:
        write_database(tmp_path, sample_rooms(), sample_meta())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    replace = os.replace
    calls = 0

    def fail_second(src, dst):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("file locked")
        replace(src, dst)

    monkeypatch.setattr(storage.os, "replace", fail_second)
    with pytest.raises(StorageError, match="file locked"):
        write_database(tmp_path, sample_rooms()[:1], sample_meta(1))
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_invalid_temp_of_same_length_is_not_published(tmp_path, monkeypatch):
    rooms = sample_rooms()
    incorrect = storage.serialize_rooms(list(reversed(rooms)))
    monkeypatch.setattr(storage, "serialize_rooms", lambda _: incorrect)
    with pytest.raises(StorageError):
        write_database(tmp_path, rooms, sample_meta())
    assert not list(tmp_path.iterdir())


def test_round_trip_failure_keeps_previous_database(tmp_path, monkeypatch):
    write_database(tmp_path, sample_rooms(), sample_meta())
    before = (tmp_path / ROOMS_FILE).read_bytes()
    monkeypatch.setattr(storage, "serialize_rooms", lambda rooms: "[]\n")
    with pytest.raises(StorageError):
        write_database(tmp_path, sample_rooms(), sample_meta())
    assert (tmp_path / ROOMS_FILE).read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_load_missing_or_corrupted(tmp_path):
    path = tmp_path / ROOMS_FILE
    assert load_rooms(path) is None
    path.write_text("{not json", encoding="utf-8")
    assert load_rooms(path) is None
    path.write_text('[{"id": "x"}]', encoding="utf-8")
    assert load_rooms(path) is None


def test_os_replace_is_used_for_atomic_swap(tmp_path, monkeypatch):
    calls = []
    real_replace = os.replace
    monkeypatch.setattr(storage.os, "replace", lambda s, d: (calls.append((os.path.basename(s), os.path.basename(d))), real_replace(s, d)))
    write_database(tmp_path, sample_rooms(), sample_meta())
    assert calls == [(META_FILE + ".tmp", META_FILE), (ROOMS_FILE + ".tmp", ROOMS_FILE)]
