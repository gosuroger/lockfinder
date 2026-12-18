"""Pobiera ranking escape roomów Lockme i aktualizuje data/rooms.json oraz data/rooms-meta.json.

Użycie:
    python scripts/scrape_rooms.py [--data-dir data] [--delay 1.5] [--dry-run] [--verbose]

Kody wyjścia: 0 – sukces (baza zaktualizowana lub bez zmian), 1 – błąd (poprzednia baza zachowana).
"""

from __future__ import annotations

import argparse
import logging
import math
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lockfinder_rooms.config import DEFAULT_DATA_DIR, ScrapeSettings  # noqa: E402
from lockfinder_rooms.scraper import ScrapeError, run  # noqa: E402
from lockfinder_rooms.storage import StorageError  # noqa: E402


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    defaults = ScrapeSettings()
    parser = argparse.ArgumentParser(description="Aktualizacja bazy escape roomów LockFinder z rankingu Lockme.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="katalog z rooms.json (domyślnie data/)")
    parser.add_argument("--delay", type=float, default=defaults.delay_seconds, help="odstęp między żądaniami w sekundach")
    parser.add_argument("--timeout", type=float, default=defaults.timeout_seconds, help="timeout żądania w sekundach")
    parser.add_argument("--max-retries", type=int, default=defaults.max_retries, help="liczba ponowień żądania")
    parser.add_argument("--max-pages", type=int, default=defaults.max_ranking_pages, help="limit stron rankingu")
    parser.add_argument(
        "--min-count-ratio",
        type=float,
        default=defaults.min_count_ratio,
        help="minimalny stosunek nowej liczby pokoi do poprzedniej (ochrona przed niepełnym wynikiem)",
    )
    parser.add_argument("--dry-run", action="store_true", help="pobierz i zwaliduj, ale niczego nie zapisuj")
    parser.add_argument("-v", "--verbose", action="store_true", help="szczegółowe logi")
    args = parser.parse_args(argv)
    if not math.isfinite(args.delay) or args.delay < 0.5:
        parser.error("--delay musi wynosić co najmniej 0.5 s")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout musi być dodatni")
    if args.max_retries < 0:
        parser.error("--max-retries nie może być ujemne")
    if args.max_pages < 1:
        parser.error("--max-pages musi wynosić co najmniej 1")
    if not 0 < args.min_count_ratio <= 1:
        parser.error("--min-count-ratio musi być większe od 0 i nie większe niż 1")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.INFO if args.verbose else logging.WARNING)
    settings = replace(
        ScrapeSettings(),
        delay_seconds=args.delay,
        timeout_seconds=args.timeout,
        max_retries=args.max_retries,
        max_ranking_pages=args.max_pages,
        min_count_ratio=args.min_count_ratio,
    )
    try:
        result = run(args.data_dir, settings, dry_run=args.dry_run)
    except (ScrapeError, StorageError) as exc:
        logging.error("Aktualizacja przerwana, poprzednia baza pozostaje bez zmian.\n%s", exc)
        return 1

    meta = result.meta
    logging.info("Pokoje: %d (deklarowane: %s), strony: %d", meta.roomsCount, meta.declaredCount, meta.pagesCount)
    missing = ", ".join(f"{k}={v}" for k, v in meta.missingData.items() if v)
    logging.info("Brakujące dane: %s", missing or "brak")
    for warning in result.report.warnings:
        logging.warning(warning)
    if args.dry_run:
        logging.info("Tryb --dry-run: nic nie zapisano (zmiany: %s)", "tak" if result.changed else "nie")
    elif result.written:
        logging.info("Zapisano %s", args.data_dir)
    else:
        logging.info("Brak zmian w danych – pliki nie zostały nadpisane")
    return 0


if __name__ == "__main__":
    sys.exit(main())
