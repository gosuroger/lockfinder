from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .models import Room

MISSING_DATA_FIELDS = (
    "rankingPosition",
    "city",
    "voivodeship",
    "company",
    "branch",
    "address",
    "thumbnailUrl",
    "minPlayers",
    "maxPlayers",
    "rating",
    "reviewsCount",
    "inPreparation",
)

STRUCTURE_THRESHOLD = 0.2


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    missing: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def missing_data_report(rooms: list[Room]) -> dict[str, int]:
    return {name: sum(1 for room in rooms if getattr(room, name) is None) for name in MISSING_DATA_FIELDS}


def validate_rooms(
    rooms: list[Room],
    *,
    declared_counts: set[int],
    previous_count: int | None,
    min_count_ratio: float,
) -> ValidationReport:
    """Whole-database checks run before anything is written to data/."""
    report = ValidationReport()
    if not rooms:
        report.errors.append("baza nie zawiera żadnych pokoi")
        return report

    for label, values in (("ID", [r.id for r in rooms]), ("URL", [r.url for r in rooms])):
        duplicates = sorted(str(v) for v, n in Counter(values).items() if n > 1)
        if duplicates:
            report.errors.append(f"zduplikowane {label}: {', '.join(duplicates[:10])}")

    if [r.listPosition for r in rooms] != list(range(1, len(rooms) + 1)):
        report.errors.append("pozycje listy nie tworzą ciągłej sekwencji 1..N w kolejności rankingu")

    if len(declared_counts) != 1:
        report.errors.append("brak jednoznacznej deklarowanej liczby pokoi w rankingu")
    elif len(rooms) not in declared_counts:
        declared = ", ".join(str(c) for c in sorted(declared_counts))
        report.errors.append(f"pobrano {len(rooms)} pokoi, a serwis deklaruje {declared}")

    if previous_count and len(rooms) < previous_count * min_count_ratio:
        report.errors.append(
            f"liczba pokoi spadła z {previous_count} do {len(rooms)} (próg {min_count_ratio:.0%}) – możliwa zmiana źródła"
        )

    report.missing = missing_data_report(rooms)
    limit = len(rooms) * STRUCTURE_THRESHOLD
    for name, label in (("minPlayers", "liczby osób"), ("city", "miasta"), ("company", "firmy"), ("thumbnailUrl", "miniatury")):
        if report.missing[name] > limit:
            report.errors.append(f"brak {label} dla {report.missing[name]} pokoi – możliwa zmiana struktury źródła")
    rated = len(rooms) - report.missing["rating"]
    if rated < len(rooms) * 0.5:
        report.errors.append(f"tylko {rated} z {len(rooms)} pokoi ma ocenę – możliwa zmiana struktury źródła")

    for room in rooms:
        if room.rating is not None and room.reviewsCount is None:
            report.warnings.append(f"pokój {room.id}: ocena bez liczby opinii")
        if room.inPreparation and room.rating is not None:
            report.warnings.append(f"pokój {room.id}: w przygotowaniu, a ma ocenę")
    return report
