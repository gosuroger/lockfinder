from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .config import BASE_URL, POLAND_PATH_PREFIX, RANKING_URL, VOIVODESHIPS

ROOM_ID_RE = re.compile(r"/escape-room/[^/]+/(\d+)-[^/]+/?$")
ROOM_PATH_RE = re.compile(r"^/pl/poland/(?:[^/]+/){1,3}escape-room/[^/]+/\d+-[^/]+/?$")
RANKING_PAGE_RE = re.compile(re.escape(RANKING_URL) + r"(?:\?page=[0-9]+)?")
PLAYERS_RE = re.compile(r"^(\d+)\s*(?:[-–—]\s*(\d+))?$")
RATING_TITLE_RE = re.compile(
    r"Ocena og[oó]lna\s*[-–]\s*(\d+(?:[.,]\d+)?)(?:\s*\((\d[\d\s]*?)\s*opini\w*\))?", re.IGNORECASE
)
IN_PREPARATION_LABEL = "dostępny wkrótce"


class StructureError(ValueError):
    """The source document does not have the expected structure."""


@dataclass(frozen=True)
class LdItem:
    id: int
    url: str
    name: str | None
    image: str | None
    position: int


@dataclass(frozen=True)
class RankingCard:
    id: int
    url: str
    name: str | None
    company: str | None
    city: str | None
    voivodeship: str | None
    min_players: int | None
    max_players: int | None
    rating: float | None
    reviews_count: int | None
    in_preparation: bool | None
    thumbnail_url: str | None


@dataclass(frozen=True)
class RankingEntry:
    id: int
    position: int
    url: str
    name: str
    company: str | None
    city: str | None
    voivodeship: str | None
    min_players: int | None
    max_players: int | None
    rating: float | None
    reviews_count: int | None
    in_preparation: bool | None
    thumbnail_url: str | None


@dataclass
class RankingPage:
    url: str
    entries: list[RankingEntry]
    declared_count: int | None
    next_url: str | None
    warnings: list[str] = field(default_factory=list)


def normalize_space(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(text.split())
    return cleaned or None


def absolute_url(href: str, base: str = BASE_URL) -> str:
    return urljoin(base + "/", href)


def extract_room_id(url: str | None) -> int | None:
    """Room ID is the number prefixing the segment after the operator: .../escape-room/8-gates/1353-name -> 1353."""
    if not url:
        return None
    match = ROOM_ID_RE.search(urlsplit(url).path)
    return int(match.group(1)) if match else None


def is_polish_room_url(url: str) -> bool:
    return url.startswith((POLAND_PATH_PREFIX, BASE_URL + POLAND_PATH_PREFIX)) and bool(
        ROOM_PATH_RE.fullmatch(urlsplit(url).path)
    )


def voivodeship_from_url(url: str) -> str | None:
    """Voivodeship display name from the first segment after /pl/poland/, only for known slugs."""
    path = urlsplit(url).path
    if not path.startswith(POLAND_PATH_PREFIX):
        return None
    segments = [s for s in path[len(POLAND_PATH_PREFIX):].split("/") if s]
    return VOIVODESHIPS.get(segments[0]) if segments else None


def parse_players(text: str | None) -> tuple[int | None, int | None]:
    text = normalize_space(text)
    if not text:
        return None, None
    match = PLAYERS_RE.match(text)
    if not match:
        return None, None
    low = int(match.group(1))
    high = int(match.group(2)) if match.group(2) else low
    if low <= 0 or high < low:
        return None, None
    return low, high


def parse_rating_title(title: str | None) -> tuple[float | None, int | None]:
    """'Ocena ogólna - 9.8 (1 234 opinii)' -> (9.8, 1234)."""
    if not title:
        return None, None
    match = RATING_TITLE_RE.search(title)
    if not match:
        return None, None
    rating = float(match.group(1).replace(",", "."))
    count = int(re.sub(r"\D", "", match.group(2))) if match.group(2) else None
    return rating, count


def _ensure_html(html: str) -> BeautifulSoup:
    if not html or not html.strip():
        raise StructureError("empty response body")
    lowered = html[:5000].lower()
    if "<html" not in lowered and "<body" not in lowered:
        raise StructureError("response is not an HTML document")
    return BeautifulSoup(html, "html.parser")


def _json_ld_objects(soup: BeautifulSoup) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string if script.string is not None else script.get_text()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise StructureError(f"invalid JSON-LD: {exc}") from exc
        pending = list(data) if isinstance(data, list) else [data]
        while pending:
            item = pending.pop(0)
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("@graph"), list):
                pending.extend(item["@graph"])
            else:
                objects.append(item)
    return objects


def _ld_text(value: Any) -> str | None:
    """JSON-LD names may be plain strings or {"default": ..., "translations": {"pl": ...}}."""
    if isinstance(value, str):
        return normalize_space(value)
    if isinstance(value, dict):
        translations = value.get("translations")
        if isinstance(translations, dict) and isinstance(translations.get("pl"), str):
            return normalize_space(translations["pl"])
        if isinstance(value.get("default"), str):
            return normalize_space(value["default"])
    return None


def parse_item_list_json_ld(soup: BeautifulSoup) -> list[LdItem] | None:
    """Items of the ranking ItemList; None when the page has no ItemList at all."""
    item_lists = [o for o in _json_ld_objects(soup) if o.get("@type") == "ItemList"]
    if not item_lists:
        return None
    if len(item_lists) > 1:
        raise StructureError("more than one ItemList JSON-LD block")
    elements = item_lists[0].get("itemListElement", [])
    if not isinstance(elements, list):
        raise StructureError("ItemList.itemListElement is not a list")
    items: list[LdItem] = []
    for element in elements:
        if not isinstance(element, dict):
            raise StructureError("ItemList element is not an object")
        url = element.get("url")
        position = element.get("position")
        if not isinstance(url, str) or not url:
            raise StructureError("ItemList element without url")
        if isinstance(position, str) and position.isdigit():
            position = int(position)
        if not isinstance(position, int) or isinstance(position, bool) or position <= 0:
            raise StructureError(f"ItemList element with invalid position: {position!r}")
        url = absolute_url(url)
        room_id = extract_room_id(url)
        if room_id is None or not is_polish_room_url(url):
            raise StructureError(f"unexpected room url in JSON-LD: {url}")
        image = element.get("image")
        items.append(
            LdItem(
                id=room_id,
                url=url,
                name=_ld_text(element.get("name")),
                image=absolute_url(image) if isinstance(image, str) and image else None,
                position=position,
            )
        )
    return items


def _text(tag: Tag | None) -> str | None:
    return normalize_space(tag.get_text(" ", strip=True)) if tag else None


def _card_link(article: Tag) -> str | None:
    for anchor in article.select("header.name a[href], a[href]"):
        href = anchor.get("href")
        if isinstance(href, str) and "/escape-room/" in href and extract_room_id(href) is not None:
            return absolute_url(href)
    return None


def _in_preparation(article: Tag) -> bool | None:
    """True for the 'Dostępny wkrótce' badge; None when the tile is marked closed with an unknown label."""
    labels = [(_text(c) or "").lower() for c in article.select("figure figcaption")]
    if any(IN_PREPARATION_LABEL in label for label in labels):
        return True
    if "closed" in (article.get("class") or []) or article.select_one(".profile_tile_body.closed") is not None:
        return None
    return False


def parse_ranking_cards(soup: BeautifulSoup) -> list[RankingCard]:
    cards: list[RankingCard] = []
    for article in soup.select('article.room[id^="room-article-"]'):
        raw_id = str(article.get("id", ""))[len("room-article-"):]
        if not raw_id.isdigit():
            raise StructureError(f"unexpected card id attribute: {article.get('id')!r}")
        room_id = int(raw_id)
        url = _card_link(article)
        if url is None:
            raise StructureError(f"card {room_id} has no room link")
        if not is_polish_room_url(url) or extract_room_id(url) != room_id:
            raise StructureError(f"card {room_id} links to a different room: {url}")

        rating_tag = article.select_one("span.full_rating span.rating[title]")
        rating, reviews = parse_rating_title(str(rating_tag.get("title")) if rating_tag else None)
        min_players, max_players = parse_players(_text(article.select_one('[title="Liczba osób"]')))
        city_tag = article.select_one("a.city")
        city = (normalize_space(str(city_tag.get("title") or "")) or _text(city_tag)) if city_tag else None
        img = article.select_one("img[src]")
        thumb = img.get("src") if img else None

        cards.append(
            RankingCard(
                id=room_id,
                url=url,
                name=_text(article.select_one("header.name h3")),
                company=_text(article.select_one("a.company")),
                city=city,
                voivodeship=voivodeship_from_url(url),
                min_players=min_players,
                max_players=max_players,
                rating=rating,
                reviews_count=reviews,
                in_preparation=_in_preparation(article),
                thumbnail_url=absolute_url(thumb) if isinstance(thumb, str) and thumb else None,
            )
        )
    return cards


def parse_declared_count(soup: BeautifulSoup) -> int | None:
    tag = soup.select_one('a.act[href$="/ranking-escape-room"] small.count')
    if tag is None:
        return None
    digits = "".join(tag.get_text().split())
    if not digits.isdecimal():
        raise StructureError("nieprawidłowa deklarowana liczba pokoi")
    return int(digits)


def parse_next_page_url(soup: BeautifulSoup) -> str | None:
    anchor = soup.select_one("section.pagination a.more_button")
    if anchor is None:
        return None
    href = anchor.get("href")
    if not isinstance(href, str) or not href.strip():
        raise StructureError("brak odnośnika w przycisku paginacji")
    url = urljoin(RANKING_URL, href)
    if not RANKING_PAGE_RE.fullmatch(url):
        raise StructureError("odnośnik paginacji nie prowadzi do polskiego rankingu escape roomów")
    return url


def parse_ranking_page(html: str, url: str) -> RankingPage:
    soup = _ensure_html(html)
    declared = parse_declared_count(soup)
    ld_items = parse_item_list_json_ld(soup)
    cards = parse_ranking_cards(soup)

    if declared is None and soup.select_one("section.pagination") is None:
        raise StructureError("page does not look like the Lockme ranking (no counter, no pagination)")
    if ld_items is None and cards:
        raise StructureError("ranking cards present but ItemList JSON-LD missing")
    ld_items = ld_items or []

    warnings: list[str] = []
    cards_by_id: dict[int, RankingCard] = {}
    for card in cards:
        if card.id in cards_by_id:
            warnings.append(f"zduplikowana karta pokoju {card.id} na stronie {url}")
            continue
        cards_by_id[card.id] = card

    ld_ids = {item.id for item in ld_items}
    if ld_ids != set(cards_by_id):
        missing_cards = sorted(ld_ids - set(cards_by_id))
        missing_ld = sorted(set(cards_by_id) - ld_ids)
        raise StructureError(f"JSON-LD and cards differ (no card: {missing_cards}, no JSON-LD: {missing_ld})")

    entries: list[RankingEntry] = []
    seen: set[int] = set()
    for item in ld_items:
        if item.id in seen:
            warnings.append(f"zduplikowany wpis JSON-LD {item.id} na stronie {url}")
            continue
        seen.add(item.id)
        card = cards_by_id[item.id]
        name = item.name or card.name
        if not name:
            raise StructureError(f"room {item.id} has no name")
        if card.in_preparation is None:
            warnings.append(f"pokój {item.id}: karta oznaczona jako zamknięta z nieznaną etykietą")
        entries.append(
            RankingEntry(
                id=item.id,
                position=item.position,
                url=item.url,
                name=name,
                company=card.company,
                city=card.city,
                voivodeship=card.voivodeship,
                min_players=card.min_players,
                max_players=card.max_players,
                rating=card.rating,
                reviews_count=card.reviews_count,
                in_preparation=card.in_preparation,
                thumbnail_url=item.image or card.thumbnail_url,
            )
        )

    return RankingPage(
        url=url,
        entries=entries,
        declared_count=declared,
        next_url=parse_next_page_url(soup),
        warnings=warnings,
    )
