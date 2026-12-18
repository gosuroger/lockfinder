from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import SCHEMA_VERSION
from .config import RANKING_URL, ScrapeSettings
from .http_client import FetchError, PoliteHttpClient
from .models import Room, RoomsMeta
from .parser import RankingEntry, StructureError, parse_ranking_page
from .storage import META_FILE, ROOMS_FILE, load_meta, load_rooms, serialize_rooms, write_database
from .validator import ValidationReport, validate_rooms

log = logging.getLogger(__name__)


class ScrapeError(RuntimeError):
    """The run cannot produce a complete, valid database."""


@dataclass
class RankingCrawl:
    entries: list[RankingEntry]
    declared_counts: set[int]
    pages_count: int
    duplicates_skipped: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    rooms: list[Room]
    meta: RoomsMeta
    report: ValidationReport
    changed: bool
    written: bool


def crawl_ranking(client: PoliteHttpClient, settings: ScrapeSettings, start_url: str = RANKING_URL) -> RankingCrawl:
    """Follow the 'next page' links until the end; any failed page aborts the whole crawl."""
    entries: list[RankingEntry] = []
    seen_ids: set[int] = set()
    visited: set[str] = set()
    declared: set[int] = set()
    warnings: list[str] = []
    url: str | None = start_url
    pages = 0
    duplicates = 0

    while url:
        if url in visited:
            raise ScrapeError(f"pętla paginacji: strona {url} wystąpiła ponownie")
        if pages >= settings.max_ranking_pages:
            raise ScrapeError(f"przekroczono limit {settings.max_ranking_pages} stron rankingu")
        visited.add(url)
        response = client.get(url)
        if response is None:
            raise ScrapeError(f"brak strony rankingu {url}")
        try:
            page = parse_ranking_page(response.text, url)
        except StructureError as exc:
            raise ScrapeError(f"nieoczekiwana struktura strony {url}: {exc}") from exc
        pages += 1
        log.info("Strona %d: %d pokoi (%s)", pages, len(page.entries), url)
        warnings.extend(page.warnings)
        if pages == 1 and page.declared_count is None:
            raise ScrapeError("brak deklarowanej liczby pokoi na pierwszej stronie rankingu")
        if page.declared_count is not None:
            declared.add(page.declared_count)
            if len(declared) > 1:
                raise ScrapeError(f"deklarowana liczba pokoi zmieniła się w trakcie pobierania: {sorted(declared)}")

        if not page.entries and page.next_url:
            raise ScrapeError(f"pusta strona {url} z odnośnikiem do kolejnej")
        for entry in page.entries:
            if entry.id in seen_ids:
                duplicates += 1
                warnings.append(f"pokój {entry.id} powtórzył się na stronie {url} – pominięty duplikat")
                continue
            seen_ids.add(entry.id)
            entries.append(entry)
        url = page.next_url

    if not entries:
        raise ScrapeError("ranking nie zawiera żadnych pokoi")
    return RankingCrawl(
        entries=entries, declared_counts=declared, pages_count=pages, duplicates_skipped=duplicates, warnings=warnings
    )


def build_rooms(entries: list[RankingEntry]) -> list[Room]:
    """Map ranking entries to the public schema; rooms without a rating get no ranking position."""
    rooms: list[Room] = []
    for entry in sorted(entries, key=lambda e: e.position):
        rooms.append(
            Room(
                id=entry.id,
                name=entry.name,
                rankingPosition=entry.position if entry.rating is not None else None,
                listPosition=entry.position,
                city=entry.city,
                voivodeship=entry.voivodeship,
                company=entry.company,
                branch=None,
                address=None,
                thumbnailUrl=entry.thumbnail_url,
                url=entry.url,
                minPlayers=entry.min_players,
                maxPlayers=entry.max_players,
                rating=entry.rating,
                reviewsCount=entry.reviews_count,
                inPreparation=entry.in_preparation,
            )
        )
    return rooms


def _timestamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def run(
    data_dir: Path,
    settings: ScrapeSettings,
    *,
    client: PoliteHttpClient | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    dry_run: bool = False,
) -> RunResult:
    """Fetch, validate and (if valid and changed) atomically replace data/rooms.json and rooms-meta.json."""
    previous = load_rooms(data_dir / ROOMS_FILE)
    owns_client = client is None
    client = client or PoliteHttpClient(settings)
    try:
        crawl = crawl_ranking(client, settings)
    except FetchError as exc:
        raise ScrapeError(f"nie udało się pobrać strony rankingu: {exc}") from exc
    finally:
        if owns_client:
            client.close()

    try:
        rooms = build_rooms(crawl.entries)
    except ValueError as exc:
        raise ScrapeError(f"dane pokoju nie spełniają schematu: {exc}") from exc

    report = validate_rooms(
        rooms,
        declared_counts=crawl.declared_counts,
        previous_count=len(previous) if previous else None,
        min_count_ratio=settings.min_count_ratio,
    )
    report.warnings = crawl.warnings + report.warnings
    if not report.ok:
        raise ScrapeError("walidacja bazy nie powiodła się:\n- " + "\n- ".join(report.errors))

    meta = RoomsMeta(
        schemaVersion=SCHEMA_VERSION,
        lastSuccessfulUpdate=_timestamp(now()),
        source=RANKING_URL,
        roomsCount=len(rooms),
        declaredCount=next(iter(crawl.declared_counts)),
        pagesCount=crawl.pages_count,
        complete=True,
        completeness={
            "allPagesFetched": True,
            "declaredCountMatched": True,
            "duplicatesSkipped": crawl.duplicates_skipped,
        },
        missingData=report.missing,
        warnings=report.warnings[:50],
    )

    rooms_path = data_dir / ROOMS_FILE
    changed = True
    if previous == rooms and rooms_path.read_text(encoding="utf-8") == serialize_rooms(rooms):
        saved = load_meta(data_dir / META_FILE)
        if (
            saved is not None
            and saved.schemaVersion == meta.schemaVersion
            and saved.source == meta.source
            and saved.roomsCount == meta.roomsCount
            and saved.missingData == meta.missingData
            and saved.completeness.get("allPagesFetched") is True
            and saved.completeness.get("declaredCountMatched") is True
        ):
            meta = saved
            changed = False
    written = False
    if changed and not dry_run:
        write_database(data_dir, rooms, meta)
        written = True
    return RunResult(rooms=rooms, meta=meta, report=report, changed=changed, written=written)
