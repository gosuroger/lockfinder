import json
from datetime import datetime, timezone

import httpx
import pytest

from helpers import (
    FakeRoom,
    fast_settings,
    fixture_text,
    make_client,
    make_rooms,
    page_html,
    page_url,
    paginated_site,
    site_handler,
    split_pages,
)
from lockfinder_rooms.scraper import ScrapeError, crawl_ranking, run
from lockfinder_rooms.storage import META_FILE, ROOMS_FILE

NOW = datetime(2026, 12, 17, 0, 17, 5, tzinfo=timezone.utc)


def run_site(tmp_path, site, *, settings=None, dry_run=False, requested=None):
    settings = settings or fast_settings()
    client = make_client(site_handler(site, requested), settings)
    return run(tmp_path, settings, client=client, now=lambda: NOW, dry_run=dry_run)


def fixture_site() -> dict[str, str]:
    return {page_url(0): fixture_text("ranking_page_0.html"), page_url(1): fixture_text("ranking_page_1.html")}


class TestCrawl:
    def test_follows_pagination_until_no_next_link(self):
        site = paginated_site(split_pages(make_rooms(25), 10), declared=25)
        requested = []
        crawl = crawl_ranking(make_client(site_handler(site, requested)), fast_settings())
        assert [e.position for e in crawl.entries] == list(range(1, 26))
        assert crawl.pages_count == 3
        assert crawl.declared_counts == {25}
        assert requested == [page_url(0), page_url(1), page_url(2)]

    def test_pagination_loop_is_detected(self):
        site = {page_url(0): page_html(make_rooms(2), declared=4, next_href="/pl/poland/ranking-escape-room")}
        with pytest.raises(ScrapeError, match="pętla"):
            crawl_ranking(make_client(site_handler(site)), fast_settings())

    @pytest.mark.parametrize("href", [
        "https://example.org/pl/poland/ranking-escape-room?page=1",
        "/pl/poland/ranking-outdoor-rooms?page=1",
        "/pl/poland/ranking-escape-room?sort=rating",
    ])
    def test_does_not_follow_links_outside_ranking(self, href):
        site = {page_url(0): page_html(make_rooms(2), declared=4, next_href=href)}
        requested = []
        with pytest.raises(ScrapeError, match="paginacji"):
            crawl_ranking(make_client(site_handler(site, requested)), fast_settings())
        assert requested == [page_url(0)]

    def test_page_limit(self):
        site = paginated_site(split_pages(make_rooms(30), 10), declared=30)
        with pytest.raises(ScrapeError, match="limit 2"):
            crawl_ranking(make_client(site_handler(site)), fast_settings(max_ranking_pages=2))

    def test_duplicates_across_pages_are_skipped(self):
        first = make_rooms(3)
        second = [FakeRoom(id=first[2].id, position=3), *make_rooms(2, start=4)]
        site = paginated_site([first, second], declared=5)
        crawl = crawl_ranking(make_client(site_handler(site)), fast_settings())
        assert [e.id for e in crawl.entries] == [1001, 1002, 1003, 1004, 1005]
        assert crawl.duplicates_skipped == 1
        assert any("duplikat" in w for w in crawl.warnings)

    def test_empty_page_with_next_link_is_error(self):
        site = {
            page_url(0): page_html([], declared=3, json_ld="", next_href="/pl/poland/ranking-escape-room?page=1"),
            page_url(1): page_html(make_rooms(3), declared=3),
        }
        with pytest.raises(ScrapeError, match="pusta strona"):
            crawl_ranking(make_client(site_handler(site)), fast_settings())

    def test_empty_ranking_is_error(self):
        site = {page_url(0): page_html([], declared=0, json_ld="")}
        with pytest.raises(ScrapeError, match="żadnych"):
            crawl_ranking(make_client(site_handler(site)), fast_settings())

    def test_structure_change_is_error(self):
        site = {page_url(0): "<html><body><h1>Nowy wygląd strony</h1></body></html>"}
        with pytest.raises(ScrapeError, match="struktura"):
            crawl_ranking(make_client(site_handler(site)), fast_settings())


class TestRun:
    def test_end_to_end_from_fixtures(self, tmp_path):
        result = run_site(tmp_path, fixture_site())
        assert result.written
        data = json.loads((tmp_path / ROOMS_FILE).read_text(encoding="utf-8"))
        assert [r["id"] for r in data] == [101, 1353, 202, 303, 404]
        assert [r["listPosition"] for r in data] == [1, 2, 3, 4, 5]
        assert [r["rankingPosition"] for r in data] == [1, 2, 3, None, None]
        assert data[0] == {
            "id": 101,
            "name": "Tajemnica Latarni",
            "rankingPosition": 1,
            "listPosition": 1,
            "city": "Gdańsk",
            "voivodeship": "Pomorskie",
            "company": "Zagadkowo",
            "branch": None,
            "address": None,
            "thumbnailUrl": "https://lock.me/cdn-cgi/image/f=auto,fit=cover,gravity=auto,q=75,w=290,h=290/https://static.lock.me/room/test-latarnia.webp",
            "url": "https://lock.me/pl/poland/pomorskie/trojmiasto/gdansk/escape-room/zagadkowo/101-tajemnica-latarni",
            "minPlayers": 2,
            "maxPlayers": 5,
            "rating": 9.6,
            "reviewsCount": 1234,
            "inPreparation": False,
        }
        assert data[2]["voivodeship"] is None
        assert (data[3]["inPreparation"], data[4]["inPreparation"]) == (False, True)

        meta = json.loads((tmp_path / META_FILE).read_text(encoding="utf-8"))
        assert meta["lastSuccessfulUpdate"] == "2026-12-17T00:17:05Z"
        assert (meta["roomsCount"], meta["declaredCount"], meta["pagesCount"], meta["complete"]) == (5, 5, 2, True)
        assert meta["missingData"]["voivodeship"] == 1
        assert meta["missingData"]["rating"] == 2
        assert meta["missingData"]["address"] == 5

    def test_unchanged_data_is_not_rewritten(self, tmp_path):
        run_site(tmp_path, fixture_site())
        meta_before = (tmp_path / META_FILE).read_text(encoding="utf-8")
        result = run(tmp_path, fast_settings(), client=make_client(site_handler(fixture_site())),
                     now=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        assert not result.changed and not result.written
        assert result.meta.lastSuccessfulUpdate == json.loads(meta_before)["lastSuccessfulUpdate"]
        assert (tmp_path / META_FILE).read_text(encoding="utf-8") == meta_before

    @pytest.mark.parametrize("bad_meta", ["{", '{"complete": false}', None])
    def test_repairs_invalid_or_missing_metadata(self, tmp_path, bad_meta):
        run_site(tmp_path, fixture_site())
        path = tmp_path / META_FILE
        if bad_meta is None:
            path.unlink()
        else:
            path.write_text(bad_meta, encoding="utf-8")
        result = run_site(tmp_path, fixture_site())
        assert result.written
        assert json.loads(path.read_text(encoding="utf-8")) == result.meta.model_dump()

    def test_dry_run_writes_nothing(self, tmp_path):
        result = run_site(tmp_path, fixture_site(), dry_run=True)
        assert result.changed and not result.written
        assert not list(tmp_path.iterdir())


class TestExistingDatabaseProtection:
    @pytest.fixture
    def existing(self, tmp_path):
        run_site(tmp_path, paginated_site(split_pages(make_rooms(20), 10), declared=20))
        return {name: (tmp_path / name).read_bytes() for name in (ROOMS_FILE, META_FILE)}

    def assert_untouched(self, tmp_path, existing):
        assert {name: (tmp_path / name).read_bytes() for name in existing} == existing
        assert not list(tmp_path.glob("*.tmp"))

    def test_failed_page_keeps_database(self, tmp_path, existing):
        site = paginated_site(split_pages(make_rooms(21), 10), declared=21)
        del site[page_url(1)]
        with pytest.raises(ScrapeError, match="nie udało się pobrać"):
            run_site(tmp_path, site)
        self.assert_untouched(tmp_path, existing)

    def test_network_outage_keeps_database(self, tmp_path, existing):
        def handler(request):
            raise httpx.ConnectError("offline")

        settings = fast_settings(max_retries=1)
        with pytest.raises(ScrapeError):
            run(tmp_path, settings, client=make_client(handler, settings), now=lambda: NOW)
        self.assert_untouched(tmp_path, existing)

    def test_persistent_429_keeps_database(self, tmp_path, existing):
        settings = fast_settings(max_retries=1)
        handler = lambda request: httpx.Response(429, headers={"Retry-After": "5"})  # noqa: E731
        with pytest.raises(ScrapeError):
            run(tmp_path, settings, client=make_client(handler, settings), now=lambda: NOW)
        self.assert_untouched(tmp_path, existing)

    def test_incomplete_result_keeps_database(self, tmp_path, existing):
        site = paginated_site(split_pages(make_rooms(19), 10), declared=21)
        with pytest.raises(ScrapeError, match="deklaruje 21"):
            run_site(tmp_path, site)
        self.assert_untouched(tmp_path, existing)

    @pytest.mark.parametrize("first,second", [(None, None), (None, 19), (20, 19), (19, 20)])
    def test_unconfirmed_count_keeps_database(self, tmp_path, existing, first, second):
        site = {
            page_url(0): page_html(make_rooms(10), declared=first, next_href=page_url(1)),
            page_url(1): page_html(make_rooms(9, start=11), declared=second),
        }
        with pytest.raises(ScrapeError, match="liczb"):
            run_site(tmp_path, site)
        self.assert_untouched(tmp_path, existing)

    def test_sudden_count_drop_keeps_database(self, tmp_path, existing):
        site = paginated_site(split_pages(make_rooms(12), 10), declared=12)
        with pytest.raises(ScrapeError, match="spadła z 20 do 12"):
            run_site(tmp_path, site)
        self.assert_untouched(tmp_path, existing)

    def test_structure_change_keeps_database(self, tmp_path, existing):
        rooms = make_rooms(20, players=None)
        site = paginated_site(split_pages(rooms, 10), declared=20)
        with pytest.raises(ScrapeError, match="liczby osób"):
            run_site(tmp_path, site)
        self.assert_untouched(tmp_path, existing)

    def test_valid_new_data_replaces_database(self, tmp_path, existing):
        result = run_site(tmp_path, paginated_site(split_pages(make_rooms(21), 10), declared=21))
        assert result.written
        assert len(json.loads((tmp_path / ROOMS_FILE).read_text(encoding="utf-8"))) == 21
