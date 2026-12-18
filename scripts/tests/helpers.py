"""Synthetic ranking pages and fake HTTP plumbing for tests (no real Lockme data)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from lockfinder_rooms.config import RANKING_URL, ScrapeSettings
from lockfinder_rooms.http_client import PoliteHttpClient

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@dataclass
class FakeRoom:
    id: int
    position: int
    name: str | None = None
    voivodeship_path: str = "pomorskie/trojmiasto/gdansk"
    company: str | None = "Firma Testowa"
    city: str | None = "Gdańsk"
    players: str | None = "2-5"
    rating: float | None = 9.0
    reviews: int | None = 10
    badge: str | None = None
    closed: bool = False

    @property
    def path(self) -> str:
        return f"/pl/poland/{self.voivodeship_path}/escape-room/firma-testowa/{self.id}-pokoj-{self.id}"

    @property
    def title(self) -> str:
        return self.name or f"Pokój {self.id}"


def card_html(room: FakeRoom) -> str:
    rating = ""
    if room.rating is not None:
        reviews = f" ({room.reviews} opinii)" if room.reviews is not None else ""
        rating = (
            '<div class="score"><span class="full_rating"><span>'
            f'<span class="rating yellow" title="Ocena ogólna - {room.rating}{reviews}"></span>'
            f"</span>{room.rating}/10</span></div>"
        )
    company = f'<a href="/pl/company/x" class="company" title="{room.company}">{room.company}</a>' if room.company else ""
    city = f'<a href="/pl/poland/ranking-escape-room/x" class="city" title="{room.city}">{room.city}</a>' if room.city else ""
    players = f'<div title="Liczba osób"><span class="round_icon"></span> {room.players}</div>' if room.players else ""
    badge = f"<figcaption>{room.badge}</figcaption>" if room.badge else ""
    closed = " closed" if room.closed else ""
    return f"""
    <article class="article profile room" id="room-article-{room.id}">
      <div class="profile_tile_body room{closed}">
        <figure><a href="{room.path}"><img src="https://lock.me/img/{room.id}-80.webp"></a>{badge}</figure>
        <div class="data">
          <header class="name"><a href="{room.path}"><h3>{room.title}</h3></a></header>
          <div class="cluster links">{rating}{company}{city}</div>
          <div class="cluster basic_info">{players}</div>
        </div>
      </div>
    </article>"""


def item_list_json(rooms: list[FakeRoom]) -> str:
    elements = [
        {
            "@type": "ListItem",
            "name": room.title,
            "image": f"https://lock.me/img/{room.id}-290.webp",
            "position": room.position,
            "url": f"https://lock.me{room.path}",
        }
        for room in rooms
    ]
    return json.dumps({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": elements})


def page_html(
    rooms: list[FakeRoom],
    *,
    declared: int | None,
    next_href: str | None = None,
    json_ld: str | None = None,
    extra_cards: list[FakeRoom] | None = None,
) -> str:
    counter = (
        f'<a href="/pl/poland/ranking-escape-room" class="act">Escape room <small class="count">{declared}</small></a>'
        if declared is not None
        else ""
    )
    ld = json_ld if json_ld is not None else item_list_json(rooms)
    ld_block = f'<script type="application/ld+json">{ld}</script>' if ld else ""
    cards = "".join(card_html(r) for r in rooms + (extra_cards or []))
    more = f'<a class="btn load_more more_button" href="{next_href}">więcej</a>' if next_href else ""
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>"
        f"<nav>{counter}</nav>{ld_block}{cards}"
        f'<section class="pagination full_width"><p>Strona</p>{more}</section>'
        "</body></html>"
    )


def page_url(page: int) -> str:
    return RANKING_URL if page == 0 else f"{RANKING_URL}?page={page}"


def paginated_site(pages: list[list[FakeRoom]], declared: int | None) -> dict[str, str]:
    site: dict[str, str] = {}
    for index, rooms in enumerate(pages):
        next_href = f"/pl/poland/ranking-escape-room?page={index + 1}" if index + 1 < len(pages) else None
        site[page_url(index)] = page_html(rooms, declared=declared, next_href=next_href)
    return site


def make_rooms(count: int, start: int = 1, **overrides) -> list[FakeRoom]:
    return [FakeRoom(id=1000 + p, position=p, **overrides) for p in range(start, start + count)]


def split_pages(rooms: list[FakeRoom], per_page: int) -> list[list[FakeRoom]]:
    return [rooms[i : i + per_page] for i in range(0, len(rooms), per_page)]


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def fast_settings(**overrides) -> ScrapeSettings:
    values = dict(delay_seconds=1.0, max_retries=2, backoff_base_seconds=2.0, backoff_max_seconds=60.0)
    values.update(overrides)
    return ScrapeSettings(**values)


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
    settings: ScrapeSettings | None = None,
    clock: FakeClock | None = None,
) -> PoliteHttpClient:
    clock = clock or FakeClock()
    return PoliteHttpClient(
        settings or fast_settings(),
        transport=httpx.MockTransport(handler),
        sleep=clock.sleep,
        clock=clock.time,
        jitter=lambda: 0.0,
    )


def site_handler(site: dict[str, str], requested: list[str] | None = None) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if requested is not None:
            requested.append(url)
        if url not in site:
            return httpx.Response(404, text="<html><body>404</body></html>")
        return httpx.Response(200, text=site[url], headers={"Content-Type": "text/html; charset=utf-8"})

    return handler
