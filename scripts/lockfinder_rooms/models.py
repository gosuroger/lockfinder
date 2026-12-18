from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Room(BaseModel):
    """Single room entry of data/rooms.json (see docs/DATA_CONTRACTS.md)."""

    model_config = ConfigDict(extra="forbid")

    id: int = Field(gt=0)
    name: str = Field(min_length=1)
    rankingPosition: int | None = Field(default=None, gt=0)
    listPosition: int = Field(gt=0)
    city: str | None = None
    voivodeship: str | None = None
    company: str | None = None
    branch: str | None = None
    address: str | None = None
    thumbnailUrl: str | None = None
    url: str
    minPlayers: int | None = Field(default=None, gt=0)
    maxPlayers: int | None = Field(default=None, gt=0)
    rating: float | None = Field(default=None, ge=0, le=10)
    reviewsCount: int | None = Field(default=None, ge=0)
    inPreparation: bool | None = None

    @field_validator("url")
    @classmethod
    def _url_absolute(cls, value: str) -> str:
        if not value.startswith("https://lock.me/pl/poland/"):
            raise ValueError(f"room url must be an absolute Lockme PL url: {value}")
        return value

    @field_validator("thumbnailUrl")
    @classmethod
    def _thumbnail_absolute(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError(f"thumbnailUrl must be an absolute https url: {value}")
        return value

    @model_validator(mode="after")
    def _consistency(self) -> "Room":
        if self.minPlayers is not None and self.maxPlayers is not None and self.minPlayers > self.maxPlayers:
            raise ValueError(f"minPlayers > maxPlayers for room {self.id}")
        if self.rankingPosition is not None and self.rankingPosition != self.listPosition:
            raise ValueError(f"rankingPosition differs from listPosition for room {self.id}")
        return self


class RoomsMeta(BaseModel):
    """Contents of data/rooms-meta.json."""

    model_config = ConfigDict(extra="forbid")

    schemaVersion: int
    lastSuccessfulUpdate: str
    source: str
    roomsCount: int = Field(gt=0)
    declaredCount: int = Field(gt=0)
    pagesCount: int = Field(gt=0)
    complete: bool
    completeness: dict[str, Any]
    missingData: dict[str, int]
    warnings: list[str]

    @field_validator("lastSuccessfulUpdate")
    @classmethod
    def _timestamp(cls, value: str) -> str:
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("brak strefy czasowej dla daty aktualizacji")
        return value

    @model_validator(mode="after")
    def _complete(self) -> "RoomsMeta":
        if not self.complete or self.declaredCount != self.roomsCount:
            raise ValueError("metadane nie potwierdzają kompletności rankingu")
        return self
