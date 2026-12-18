from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from .models import Room, RoomsMeta

log = logging.getLogger(__name__)

ROOMS_FILE = "rooms.json"
META_FILE = "rooms-meta.json"


class StorageError(RuntimeError):
    pass


def serialize_rooms(rooms: list[Room]) -> str:
    return json.dumps([room.model_dump() for room in rooms], ensure_ascii=False, indent=2) + "\n"


def serialize_meta(meta: RoomsMeta) -> str:
    return json.dumps(meta.model_dump(), ensure_ascii=False, indent=2) + "\n"


def parse_rooms_json(text: str) -> list[Room]:
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("rooms.json must contain a JSON array")
    return [Room.model_validate(item) for item in data]


def load_rooms(path: Path) -> list[Room] | None:
    try:
        return parse_rooms_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StorageError(f"nie można odczytać poprzedniej bazy: {exc}") from exc
    except ValueError as exc:
        log.warning("Istniejący plik %s jest nieczytelny (%s) – traktuję go jak brak bazy", path, exc)
        return None


def load_meta(path: Path) -> RoomsMeta | None:
    try:
        return RoomsMeta.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StorageError(f"nie można odczytać metadanych: {exc}") from exc
    except ValidationError:
        log.warning("Nieprawidłowe metadane w %s – wymagają odtworzenia", path)
        return None


def _write_temp(path: Path, content: str) -> Path:
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    return temp


def write_database(data_dir: Path, rooms: list[Room], meta: RoomsMeta) -> None:
    """Replace each file atomically, committing rooms last so it survives either write failing."""
    if meta.roomsCount != len(rooms):
        raise StorageError("liczba pokoi nie zgadza się z metadanymi")
    rooms_path = data_dir / ROOMS_FILE
    meta_path = data_dir / META_FILE
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=data_dir, prefix=".tmp-") as folder:
            staging = Path(folder)
            rooms_temp = _write_temp(staging / ROOMS_FILE, serialize_rooms(rooms))
            meta_temp = _write_temp(staging / META_FILE, serialize_meta(meta))
            if parse_rooms_json(rooms_temp.read_text(encoding="utf-8")) != rooms:
                raise StorageError("zawartość pliku tymczasowego różni się od zwalidowanej bazy")
            if RoomsMeta.model_validate_json(meta_temp.read_bytes()) != meta:
                raise StorageError("niezgodność metadanych po zapisie pliku tymczasowego")

            backup = staging / META_FILE
            if meta_path.exists():
                shutil.copyfile(meta_path, backup)
            os.replace(meta_temp, meta_path)
            try:
                os.replace(rooms_temp, rooms_path)
            except OSError:
                if backup.exists():
                    os.replace(backup, meta_path)
                else:
                    meta_path.unlink()
                raise
    except (OSError, ValueError) as exc:
        raise StorageError(f"zapis bazy nie powiódł się: {exc}") from exc
