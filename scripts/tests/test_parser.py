import json

import pytest
from bs4 import BeautifulSoup

from helpers import FakeRoom, card_html, fixture_text, page_html
from lockfinder_rooms.parser import (
    StructureError,
    extract_room_id,
    is_polish_room_url,
    parse_declared_count,
    parse_item_list_json_ld,
    parse_next_page_url,
    parse_players,
    parse_ranking_cards,
    parse_ranking_page,
    parse_rating_title,
    voivodeship_from_url,
)

PAGE0_URL = "https://lock.me/pl/poland/ranking-escape-room"


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def ld_html(payload) -> str:
    return f'<html><body><script type="application/ld+json">{json.dumps(payload)}</script></body></html>'


class TestRoomId:
    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("https://lock.me/pl/poland/pomorskie/trojmiasto/gdansk/escape-room/zagadkowo/101-tajemnica-latarni", 101),
            ("/pl/poland/mazowieckie/warszawa/escape-room/8-bram-escape/1353-skarbiec", 1353),
            ("/pl/poland/slaskie/katowice/escape-room/2-pietro-12/77-pokoj-9-zagadek", 77),
            ("/pl/poland/slaskie/katowice/escape-room/firma/88-pokoj/", 88),
            ("/pl/poland/slaskie/katowice/escape-room/firma/88-pokoj?page=2", 88),
        ],
    )
    def test_reads_id_from_last_segment(self, url, expected):
        assert extract_room_id(url) == expected

    @pytest.mark.parametrize(
        "url",
        [None, "", "/pl/poland/ranking-escape-room", "/pl/company/8-bram-escape", "/x/abc-1",
         "/pl/poland/slaskie/katowice/escape-room/12-firma"],
    )
    def test_no_id(self, url):
        assert extract_room_id(url) is None

    def test_operator_with_number_is_not_taken_as_id(self):
        url = "https://lock.me/pl/poland/mazowieckie/warszawa/escape-room/8-gates-escape-room/1353-pokoj"
        assert extract_room_id(url) == 1353
        assert is_polish_room_url(url)

    def test_polish_room_url_shapes(self):
        assert is_polish_room_url("https://lock.me/pl/poland/jadwisin/escape-room/firma/202-dom")
        assert not is_polish_room_url("https://lock.me/pl/poland/ranking-escape-room")
        assert not is_polish_room_url("https://lock.me/en/germany/berlin/escape-room/firma/5-room")


class TestFieldParsers:
    def test_voivodeship_from_url(self):
        assert voivodeship_from_url("https://lock.me/pl/poland/malopolska/krakow/escape-room/a/1-b") == "Małopolskie"
        assert voivodeship_from_url("https://lock.me/pl/poland/slaskie/katowice/escape-room/a/1-b") == "Śląskie"
        assert voivodeship_from_url("https://lock.me/pl/poland/jadwisin/escape-room/a/1-b") is None
        assert voivodeship_from_url("https://lock.me/en/poland/slaskie/escape-room/a/1-b") is None

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("2-5", (2, 5)), (" 2 – 6 ", (2, 6)), ("4", (4, 4)), ("6-2", (None, None)), ("0-4", (None, None)),
         ("dużo", (None, None)), (None, (None, None)), ("", (None, None))],
    )
    def test_players(self, text, expected):
        assert parse_players(text) == expected

    @pytest.mark.parametrize(
        ("title", "expected"),
        [
            ("Ocena ogólna - 9.8 (104 opinie)", (9.8, 104)),
            ("Ocena ogólna - 10 (1 opinia)", (10.0, 1)),
            ("Ocena ogólna - 8,5 (25 opinii)", (8.5, 25)),
            ("Ocena ogólna - 9.6 (1\u00a0234 opinii)", (9.6, 1234)),
            ("Ocena ogólna - 9.6 (1 234 opinii)", (9.6, 1234)),
            ("Ocena ogólna - 7.2", (7.2, None)),
            ("Brak ocen", (None, None)),
            (None, (None, None)),
        ],
    )
    def test_rating_title(self, title, expected):
        assert parse_rating_title(title) == expected


class TestJsonLd:
    def test_reads_item_list_from_fixture(self):
        items = parse_item_list_json_ld(soup(fixture_text("ranking_page_0.html")))
        assert [(i.id, i.position, i.name) for i in items] == [
            (101, 1, "Tajemnica Latarni"),
            (1353, 2, "Skarbiec"),
            (202, 3, "Dom w lesie"),
        ]
        assert items[0].url.startswith("https://lock.me/pl/poland/pomorskie/")
        assert "w=290" in items[0].image

    def test_no_item_list_returns_none(self):
        assert parse_item_list_json_ld(soup(ld_html({"@type": "Organization", "name": "x"}))) is None

    def test_graph_and_relative_urls(self):
        payload = {"@graph": [{"@type": "ItemList", "itemListElement": [
            {"position": "1", "url": "/pl/poland/slaskie/katowice/escape-room/a/5-b", "name": {"default": "X", "translations": {"pl": "Y"}}}
        ]}]}
        [item] = parse_item_list_json_ld(soup(ld_html(payload)))
        assert (item.id, item.position, item.name, item.url) == (5, 1, "Y", "https://lock.me/pl/poland/slaskie/katowice/escape-room/a/5-b")

    def test_invalid_json(self):
        with pytest.raises(StructureError, match="invalid JSON-LD"):
            parse_item_list_json_ld(soup('<html><script type="application/ld+json">{"@type": "ItemList",</script></html>'))

    @pytest.mark.parametrize(
        "element",
        [
            {"position": 1},
            {"position": 0, "url": "/pl/poland/a/escape-room/b/1-c"},
            {"position": True, "url": "/pl/poland/a/escape-room/b/1-c"},
            {"position": 1, "url": "https://lock.me/pl/poland/ranking-escape-room"},
            {"position": 1, "url": "https://lock.me/en/germany/berlin/escape-room/b/1-c"},
            {"position": 1, "url": "https://example.org/pl/poland/a/escape-room/b/1-c"},
        ],
    )
    def test_invalid_elements(self, element):
        with pytest.raises(StructureError):
            parse_item_list_json_ld(soup(ld_html({"@type": "ItemList", "itemListElement": [element]})))

    def test_multiple_item_lists(self):
        payload = [{"@type": "ItemList", "itemListElement": []}, {"@type": "ItemList", "itemListElement": []}]
        with pytest.raises(StructureError, match="more than one"):
            parse_item_list_json_ld(soup(ld_html(payload)))


class TestCards:
    def test_cards_from_fixture(self):
        cards = {c.id: c for c in parse_ranking_cards(soup(fixture_text("ranking_page_0.html")))}
        assert list(cards) == [101, 1353, 202]
        latarnia = cards[101]
        assert latarnia.name == "Tajemnica Latarni"
        assert latarnia.company == "Zagadkowo"
        assert latarnia.city == "Gdańsk"
        assert latarnia.voivodeship == "Pomorskie"
        assert (latarnia.min_players, latarnia.max_players) == (2, 5)
        assert (latarnia.rating, latarnia.reviews_count) == (9.6, 1234)
        assert latarnia.in_preparation is False
        assert cards[1353].company == "8 Bram Escape"
        assert cards[202].voivodeship is None
        assert cards[202].in_preparation is False

    def test_in_preparation_badge_on_closed_tile(self):
        cards = {c.id: c for c in parse_ranking_cards(soup(fixture_text("ranking_page_1.html")))}
        assert cards[404].in_preparation is True
        assert cards[404].rating is None
        assert cards[303].in_preparation is False
        assert cards[303].rating is None

    def test_closed_tile_with_unknown_label_is_unknown(self):
        [card] = parse_ranking_cards(soup(card_html(FakeRoom(id=7, position=1, badge="Nieczynny", closed=True))))
        assert card.in_preparation is None

    def test_missing_fields_become_none(self):
        room = FakeRoom(id=7, position=1, company=None, city=None, players=None, rating=None)
        [card] = parse_ranking_cards(soup(card_html(room)))
        assert (card.company, card.city, card.min_players, card.max_players, card.rating, card.reviews_count) == (
            None, None, None, None, None, None,
        )

    def test_card_linking_to_other_room_is_rejected(self):
        html = card_html(FakeRoom(id=7, position=1)).replace('id="room-article-7"', 'id="room-article-8"')
        with pytest.raises(StructureError, match="different room"):
            parse_ranking_cards(soup(html))

    def test_card_without_link_is_rejected(self):
        with pytest.raises(StructureError, match="no room link"):
            parse_ranking_cards(soup('<article class="room" id="room-article-9"><h3>X</h3></article>'))


class TestRankingPage:
    def test_first_page(self):
        page = parse_ranking_page(fixture_text("ranking_page_0.html"), PAGE0_URL)
        assert page.declared_count == 5
        assert page.next_url == "https://lock.me/pl/poland/ranking-escape-room?page=1"
        assert [(e.id, e.position) for e in page.entries] == [(101, 1), (1353, 2), (202, 3)]
        assert page.entries[0].thumbnail_url.endswith("test-latarnia.webp") and "w=290" in page.entries[0].thumbnail_url
        assert page.warnings == []

    def test_last_page_has_no_next_link(self):
        page = parse_ranking_page(fixture_text("ranking_page_1.html"), PAGE0_URL + "?page=1")
        assert page.next_url is None
        assert [(e.id, e.position, e.in_preparation) for e in page.entries] == [(303, 4, False), (404, 5, True)]
        assert page.entries[1].voivodeship == "Małopolskie"

    def test_pagination_helpers(self):
        s = soup(page_html([], declared=12, next_href="/pl/poland/ranking-escape-room?page=3"))
        assert parse_declared_count(s) == 12
        assert parse_next_page_url(s) == "https://lock.me/pl/poland/ranking-escape-room?page=3"
        assert parse_next_page_url(soup(page_html([], declared=12, next_href="?page=2"))) == PAGE0_URL + "?page=2"
        assert parse_next_page_url(soup(page_html([], declared=12))) is None

    def test_malformed_count_is_not_combined_into_one_number(self):
        html = page_html([], declared=12).replace('class="count">12', 'class="count">1/2')
        with pytest.raises(StructureError, match="liczba"):
            parse_declared_count(soup(html))

    def test_broken_next_link_is_not_the_end_of_the_list(self):
        with pytest.raises(StructureError, match="paginacji"):
            parse_next_page_url(soup('<section class="pagination"><a class="more_button"></a></section>'))

    def test_empty_page_beyond_end(self):
        page = parse_ranking_page(page_html([], declared=5, json_ld=""), PAGE0_URL + "?page=9")
        assert page.entries == [] and page.next_url is None and page.declared_count == 5

    def test_duplicate_cards_and_ld_entries(self):
        room = FakeRoom(id=5, position=1)
        ld = json.dumps({"@type": "ItemList", "itemListElement": [
            {"position": 1, "url": f"https://lock.me{room.path}", "name": "A"},
            {"position": 1, "url": f"https://lock.me{room.path}", "name": "A"},
        ]})
        page = parse_ranking_page(page_html([room], declared=1, json_ld=ld, extra_cards=[room]), PAGE0_URL)
        assert [e.id for e in page.entries] == [5]
        assert len(page.warnings) == 2

    def test_cards_and_json_ld_must_match(self):
        a, b = FakeRoom(id=5, position=1), FakeRoom(id=6, position=2)
        with pytest.raises(StructureError, match="differ"):
            parse_ranking_page(page_html([a], declared=2, extra_cards=[b]), PAGE0_URL)

    def test_cards_without_json_ld(self):
        with pytest.raises(StructureError, match="JSON-LD missing"):
            parse_ranking_page(page_html([FakeRoom(id=5, position=1)], declared=1, json_ld=""), PAGE0_URL)

    def test_unknown_closed_label_produces_warning(self):
        room = FakeRoom(id=5, position=1, badge="Remont", closed=True)
        page = parse_ranking_page(page_html([room], declared=1), PAGE0_URL)
        assert page.entries[0].in_preparation is None
        assert any("nieznaną etykietą" in w for w in page.warnings)

    @pytest.mark.parametrize(
        "html",
        [
            "",
            "   ",
            '{"error": "rate limited"}',
            "<html><body><h1>Przerwa techniczna</h1></body></html>",
        ],
    )
    def test_invalid_or_unexpected_html(self, html):
        with pytest.raises(StructureError):
            parse_ranking_page(html, PAGE0_URL)

    def test_truncated_html_is_detected(self):
        html = fixture_text("ranking_page_0.html")
        truncated = html[: html.index('id="room-article-202"')]
        with pytest.raises(StructureError):
            parse_ranking_page(truncated, PAGE0_URL)
