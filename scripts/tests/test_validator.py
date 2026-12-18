import pytest
from pydantic import ValidationError

from lockfinder_rooms.models import Room
from lockfinder_rooms.validator import validate_rooms


def room(position: int, **overrides) -> Room:
    values = dict(
        id=100 + position,
        name=f"Pokój {position}",
        rankingPosition=position,
        listPosition=position,
        city="Gdańsk",
        voivodeship="Pomorskie",
        company="Firma",
        thumbnailUrl="https://lock.me/img.webp",
        url=f"https://lock.me/pl/poland/pomorskie/gdansk/escape-room/firma/{100 + position}-pokoj",
        minPlayers=2,
        maxPlayers=5,
        rating=9.0,
        reviewsCount=10,
        inPreparation=False,
    )
    values.update(overrides)
    return Room(**values)


def rooms(count: int) -> list[Room]:
    return [room(p) for p in range(1, count + 1)]


def check(items, declared=None, previous=None, ratio=0.9):
    return validate_rooms(items, declared_counts=declared if declared is not None else {len(items)},
                          previous_count=previous, min_count_ratio=ratio)


class TestRoomModel:
    def test_relative_url_rejected(self):
        with pytest.raises(ValidationError):
            room(1, url="/pl/poland/x/escape-room/a/1-b")

    def test_players_order(self):
        with pytest.raises(ValidationError):
            room(1, minPlayers=6, maxPlayers=2)

    def test_rating_range(self):
        with pytest.raises(ValidationError):
            room(1, rating=11)

    def test_ranking_position_must_match_list_position(self):
        with pytest.raises(ValidationError):
            room(1, rankingPosition=2)

    def test_unknown_field_rejected(self):
        with pytest.raises(ValidationError):
            Room(**room(1).model_dump(), extra="x")


class TestValidateRooms:
    def test_valid_database(self):
        report = check(rooms(10))
        assert report.ok, report.errors
        assert report.missing["branch"] == 10 and report.missing["rating"] == 0

    def test_empty(self):
        assert not check([], declared=set()).ok

    def test_duplicate_ids(self):
        items = rooms(3)
        items[2] = room(3, id=items[0].id)
        report = check(items)
        assert any("zduplikowane ID" in e for e in report.errors)

    def test_duplicate_urls(self):
        items = rooms(3)
        items[2] = room(3, url=items[0].url)
        assert any("zduplikowane URL" in e for e in check(items).errors)

    def test_positions_must_be_contiguous(self):
        items = rooms(3)
        items[2] = room(4)
        assert any("ciągłej" in e for e in check(items).errors)

    def test_declared_count_mismatch(self):
        report = check(rooms(9), declared={10})
        assert any("deklaruje 10" in e for e in report.errors)

    @pytest.mark.parametrize("declared", [set(), {3, 4}, {2, 3}])
    def test_missing_or_conflicting_counts_cannot_confirm_completeness(self, declared):
        assert not check(rooms(3), declared=declared).ok

    def test_count_drop_against_previous_database(self):
        assert not check(rooms(80), previous=100).ok
        assert check(rooms(95), previous=100).ok

    def test_structure_change_heuristics(self):
        items = [room(p, minPlayers=None, maxPlayers=None) if p <= 3 else room(p) for p in range(1, 11)]
        assert any("liczby osób" in e for e in check(items).errors)
        unrated = [room(p, rating=None, reviewsCount=None, rankingPosition=None) if p > 4 else room(p) for p in range(1, 11)]
        assert any("ocenę" in e for e in check(unrated).errors)

    def test_missing_data_report_and_warnings(self):
        items = rooms(10)
        items[9] = room(10, rating=8.0, reviewsCount=None, city=None)
        report = check(items)
        assert report.ok
        assert report.missing["reviewsCount"] == 1 and report.missing["city"] == 1
        assert any("bez liczby opinii" in w for w in report.warnings)
