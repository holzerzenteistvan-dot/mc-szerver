from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class PartnerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1200)
    category: str | None = Field(default=None, min_length=1, max_length=40)
    categories: list[str] | None = Field(default=None, min_length=1, max_length=32)
    tags: list[str] | None = Field(default=None, max_length=5)
    minecraft_version: str | None = Field(default=None, max_length=80)
    minecraft_players: str | None = Field(default=None, max_length=40)
    server_status: str | None = Field(default=None, max_length=120)
    server_address: str | None = Field(default=None, max_length=180)
    platform: str | None = Field(default=None, max_length=40)
    website_url: str | None = Field(default=None, max_length=300)
    status: Literal["active", "hidden", "deleted"] | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [item.strip()[:30] for item in value if item.strip()][:5]


class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    emoji: str = Field(default="📁", min_length=1, max_length=8)
    color: str = Field(default="#7289da", pattern=r"^#[0-9a-fA-F]{6}$")
    sort_order: int = Field(default=100, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def clean_category_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A kategória neve nem lehet üres.")
        return cleaned

    @field_validator("key")
    @classmethod
    def clean_key(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9_-]+", normalized):
            raise ValueError("A kategóriakulcs csak angol kisbetűt, számot, kötőjelet és aláhúzást tartalmazhat.")
        return normalized


class CategoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=60)
    emoji: str | None = Field(default=None, min_length=1, max_length=8)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    sort_order: int | None = Field(default=None, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A kategória neve nem lehet üres.")
        return cleaned


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    show_expired_links: bool
