"""Request/response validation (Pydantic v2). Every user-supplied field has explicit bounds."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .security import PASSWORD_RE, USERNAME_RE, clean_text

AVATARS = [f"reel-{i}" for i in range(1, 13)]
GENRES = ["Action", "Adventure", "Animation", "Children", "Comedy", "Crime", "Documentary", "Drama", "Fantasy",
          "Film-Noir", "Horror", "IMAX", "Musical", "Mystery", "Romance", "Sci-Fi", "Thriller", "War", "Western"]


class RegisterIn(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=60)
    birth_date: date

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        if not USERNAME_RE.match(v):
            raise ValueError("Kullanıcı adı yalnızca harf, rakam, _ ve . içerebilir (3-30)")
        return v.lower()

    @field_validator("password")
    @classmethod
    def _p(cls, v: str) -> str:
        if not PASSWORD_RE.match(v):
            raise ValueError("Şifre en az 8 karakter olmalı ve harf ile rakam içermeli")
        return v

    @field_validator("display_name")
    @classmethod
    def _d(cls, v: str) -> str:
        v = clean_text(v, 60)
        if not v:
            raise ValueError("Görünen ad boş olamaz")
        return v

    @field_validator("birth_date")
    @classmethod
    def _b(cls, v: date) -> date:
        today = date.today()
        age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
        if age < 13:
            raise ValueError("CineMate'i kullanmak için en az 13 yaşında olmalısın")
        if age > 120:
            raise ValueError("Geçerli bir doğum tarihi gir")
        return v


class LoginIn(BaseModel):
    login: str = Field(min_length=3, max_length=254)  # email or username
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=60)
    bio: str | None = Field(default=None, max_length=300)
    avatar: str | None = None
    fav_genres: list[str] | None = Field(default=None, max_length=8)
    languages: list[str] | None = Field(default=None, max_length=10)
    discovery_mode: Literal["mainstream", "balanced", "explorer"] | None = None

    @field_validator("display_name", "bio")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        return None if v is None else clean_text(v, 300)

    @field_validator("avatar")
    @classmethod
    def _av(cls, v: str | None) -> str | None:
        if v is not None and v not in AVATARS:
            raise ValueError("Geçersiz avatar")
        return v

    @field_validator("fav_genres")
    @classmethod
    def _g(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and any(g not in GENRES for g in v):
            raise ValueError("Geçersiz tür")
        return v

    @field_validator("languages")
    @classmethod
    def _l(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else [clean_text(x, 40) for x in v if clean_text(x, 40)]


class PrivacyUpdate(BaseModel):
    discover_enabled: bool | None = None
    profile_private: bool | None = None
    hide_history: bool | None = None


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _p(cls, v: str) -> str:
        if not PASSWORD_RE.match(v):
            raise ValueError("Şifre en az 8 karakter olmalı ve harf ile rakam içermeli")
        return v


class DeleteAccount(BaseModel):
    password: str = Field(max_length=128)


class EntryUpdate(BaseModel):
    """Partial update of the user's relationship with one film."""
    watched: bool | None = None
    watched_on: date | None = None
    rating: float | None = Field(default=None, ge=0, le=5)  # 0 clears the rating
    favorite: bool | None = None
    watchlist: bool | None = None
    not_interested: bool | None = None
    review: str | None = Field(default=None, max_length=5000)

    @field_validator("rating")
    @classmethod
    def _r(cls, v: float | None) -> float | None:
        if v is None or v == 0:
            return v
        if v < 1 or (v * 2) != int(v * 2):
            raise ValueError("Puan 1-5 arası, yarım yıldız adımlarıyla olmalı")
        return v

    @field_validator("review")
    @classmethod
    def _rv(cls, v: str | None) -> str | None:
        return None if v is None else clean_text(v, 5000)


class OnboardingIn(BaseModel):
    ratings: dict[int, float] = Field(default_factory=dict, max_length=200)
    favorites: list[int] = Field(default_factory=list, max_length=20)
    fav_genres: list[str] = Field(default_factory=list, max_length=8)
    discovery_mode: Literal["mainstream", "balanced", "explorer"] = "balanced"

    @field_validator("ratings")
    @classmethod
    def _r(cls, v: dict[int, float]) -> dict[int, float]:
        for r in v.values():
            if r < 1 or r > 5 or (r * 2) != int(r * 2):
                raise ValueError("Puan 1-5 arası olmalı")
        return v


class ListIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    is_public: bool = True

    @field_validator("name", "description")
    @classmethod
    def _c(cls, v: str) -> str:
        return clean_text(v, 500)


class ListItemIn(BaseModel):
    movie_id: int


class RecommendIn(BaseModel):
    query: str | None = Field(default=None, max_length=300)
    genres: list[str] = Field(default_factory=list, max_length=6)
    exclude_genres: list[str] = Field(default_factory=list, max_length=6)
    year_min: int | None = Field(default=None, ge=1900, le=2100)
    year_max: int | None = Field(default=None, ge=1900, le=2100)
    runtime_min: int | None = Field(default=None, ge=0, le=600)
    runtime_max: int | None = Field(default=None, ge=0, le=600)
    languages: list[str] = Field(default_factory=list, max_length=6)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    include_watched: bool = False
    hidden_gems: bool = False
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=200)


class FeedbackIn(BaseModel):
    movie_id: int
    event: Literal["shown", "opened", "dismissed", "saved"]
    query: str | None = Field(default=None, max_length=300)


class SwipeIn(BaseModel):
    user_id: int
    liked: bool


class ReportIn(BaseModel):
    user_id: int
    reason: Literal["spam", "harassment", "inappropriate", "fake", "underage", "other"]
    details: str = Field(default="", max_length=1000)

    @field_validator("details")
    @classmethod
    def _c(cls, v: str) -> str:
        return clean_text(v, 1000)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    movie_id: int | None = None

    @field_validator("body")
    @classmethod
    def _c(cls, v: str) -> str:
        v = clean_text(v, 2000)
        if not v:
            raise ValueError("Mesaj boş olamaz")
        return v


class SharedItemIn(BaseModel):
    movie_id: int


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    username: str
    display_name: str
    bio: str
    avatar: str
    birth_date: date
    fav_genres: list[str]
    languages: list[str]
    discovery_mode: str
    discover_enabled: bool
    profile_private: bool
    hide_history: bool
    onboarded: bool
    created_at: datetime
    is_guest: bool = False
    can_match: bool = False
