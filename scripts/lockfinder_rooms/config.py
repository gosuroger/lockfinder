from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BASE_URL = "https://lock.me"
RANKING_URL = f"{BASE_URL}/pl/poland/ranking-escape-room"
POLAND_PATH_PREFIX = "/pl/poland/"

USER_AGENT = "LockFinder-rooms/0.1 (private non-commercial; daily ranking snapshot)"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = REPO_ROOT / "data"

VOIVODESHIPS: dict[str, str] = {
    "dolnoslaskie": "Dolnośląskie",
    "kujawsko-pomorskie": "Kujawsko-Pomorskie",
    "lubelskie": "Lubelskie",
    "lubuskie": "Lubuskie",
    "lodzkie": "Łódzkie",
    "malopolska": "Małopolskie",
    "malopolskie": "Małopolskie",
    "mazowieckie": "Mazowieckie",
    "opolskie": "Opolskie",
    "podkarpackie": "Podkarpackie",
    "podlaskie": "Podlaskie",
    "pomorskie": "Pomorskie",
    "slaskie": "Śląskie",
    "swietokrzyskie": "Świętokrzyskie",
    "warminsko-mazurskie": "Warmińsko-Mazurskie",
    "wielkopolskie": "Wielkopolskie",
    "zachodniopomorskie": "Zachodniopomorskie",
}


@dataclass(frozen=True)
class ScrapeSettings:
    delay_seconds: float = 1.5
    timeout_seconds: float = 30.0
    max_retries: int = 4
    backoff_base_seconds: float = 2.0
    backoff_max_seconds: float = 60.0
    max_retry_after_seconds: float = 300.0
    max_ranking_pages: int = 300
    min_count_ratio: float = 0.9
