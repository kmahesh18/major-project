"""Environment settings with safe credential handling.

Loads configuration from .env file. Never logs, prints, or serializes
credentials. Access tokens are managed at call sites, not cached here.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Project settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Data root ──────────────────────────────────────────────────
    cloudremoval_data_root: Path = Field(
        default=Path("./data").resolve(),
        validation_alias=AliasChoices(
            "CLOUDREMOVAL_DATA_ROOT",
            "CLOUDBRIDGE_DATA_ROOT",
            "cloudremoval_data_root",
            "cloudbridge_data_root",
        ),
        description="Absolute path to the external data directory.",
    )

    @property
    def data_root(self) -> Path:
        return self.cloudremoval_data_root

    # ── Bhoonidhi credentials (never logged) ──────────────────────
    bhoonidhi_username: str = Field(
        default="",
        description="Bhoonidhi API username.",
        repr=False,
    )
    bhoonidhi_password: str = Field(
        default="",
        description="Bhoonidhi API password.",
        repr=False,
    )

    # ── Optional HuggingFace credentials ──────────────────────────
    hf_token: str = Field(
        default="",
        description="HuggingFace API token.",
        repr=False,
    )
    hf_username: str = Field(
        default="",
        description="HuggingFace username.",
    )

    @field_validator("cloudremoval_data_root")
    @classmethod
    def _validate_data_root(cls, v: Path) -> Path:
        v = v.expanduser().resolve()
        if not v.exists():
            v.mkdir(parents=True, exist_ok=True)
        if not v.is_dir():
            raise ValueError(f"CLOUDREMOVAL_DATA_ROOT is not a directory: {v}")
        return v

    # ── Convenience paths ─────────────────────────────────────────

    @property
    def catalogue_dir(self) -> Path:
        return self._ensure_subdir("catalogue")

    @property
    def raw_dir(self) -> Path:
        return self._ensure_subdir("raw")

    @property
    def interim_dir(self) -> Path:
        return self._ensure_subdir("interim")

    @property
    def processed_dir(self) -> Path:
        return self._ensure_subdir("processed")

    @property
    def manifests_dir(self) -> Path:
        return self._ensure_subdir("manifests")

    @property
    def patches_dir(self) -> Path:
        return self._ensure_subdir("patches")

    @property
    def qc_dir(self) -> Path:
        return self._ensure_subdir("qc")

    @property
    def checkpoints_dir(self) -> Path:
        return self._ensure_subdir("checkpoints")

    @property
    def metrics_dir(self) -> Path:
        return self._ensure_subdir("metrics")

    @property
    def predictions_dir(self) -> Path:
        return self._ensure_subdir("predictions")

    def _ensure_subdir(self, name: str) -> Path:
        d = self.cloudremoval_data_root / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def has_bhoonidhi_credentials(self) -> bool:
        return bool(self.bhoonidhi_username and self.bhoonidhi_password)

    def __repr__(self) -> str:
        """Safe repr that never shows credentials."""
        return (
            f"Settings(data_root={self.cloudremoval_data_root!r}, "
            f"bhoonidhi_user={'set' if self.bhoonidhi_username else 'unset'}, "
            f"hf_user={self.hf_username or 'unset'})"
        )

    def __str__(self) -> str:
        return self.__repr__()


_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Return the singleton settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
