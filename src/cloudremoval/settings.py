"""Environment settings with safe credential handling.

Loads configuration from the repository-local ``.env`` file. Runtime data is
kept under the ignored ``data/liss4-cloud-removal-data`` subtree so the whole
project is portable as one directory while source files remain protected from
accidental artifact writes. Credentials are never logged or serialized.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PROJECT_DATA_ROOT = REPOSITORY_ROOT / "data" / "liss4-cloud-removal-data"


def external_path(path: Path) -> Path:
    """Resolve an artifact path under the single project data root.

    The historical implementation required an external data directory. The
    project now intentionally keeps ignored data beside the source tree, so
    allowing the entire repository would be too broad: source files and
    configuration must still be protected. The data root and its descendants
    are the only accepted runtime destinations.
    """
    resolved = path.expanduser().resolve()
    allowed_root = PROJECT_DATA_ROOT.resolve()
    if not allowed_root.is_relative_to(REPOSITORY_ROOT.resolve()):
        raise ValueError("Project data root must not be a symlink outside the repository")
    if resolved != allowed_root and not resolved.is_relative_to(allowed_root):
        raise ValueError(
            "Runtime artifacts must be stored under "
            f"{allowed_root}; paths outside the project data root are refused"
        )
    return resolved


class Settings(BaseSettings):
    """Project settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    # ── Data root ──────────────────────────────────────────────────
    cloudremoval_data_root: Path = Field(
        default=PROJECT_DATA_ROOT,
        validation_alias=AliasChoices("CLOUDREMOVAL_DATA_ROOT", "cloudremoval_data_root"),
        description="Absolute path to the ignored project data directory.",
    )

    @property
    def data_root(self) -> Path:
        return self.cloudremoval_data_root

    # ── Bhoonidhi credentials (never logged) ──────────────────────
    bhoonidhi_username: str = Field(
        default="",
        description="Bhoonidhi API username.",
        repr=False,
        exclude=True,
    )
    bhoonidhi_password: str = Field(
        default="",
        description="Bhoonidhi API password.",
        repr=False,
        exclude=True,
    )

    # ── Optional HuggingFace credentials ──────────────────────────
    hf_token: str = Field(
        default="",
        description="HuggingFace API token.",
        repr=False,
        exclude=True,
    )
    hf_username: str = Field(
        default="",
        description="HuggingFace username.",
        repr=False,
        exclude=True,
    )

    @field_validator("cloudremoval_data_root")
    @classmethod
    def _validate_data_root(cls, v: Path) -> Path:
        v = external_path(v)
        if v.exists() and not v.is_dir():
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
        d = external_path(self.cloudremoval_data_root / name)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def has_bhoonidhi_credentials(self) -> bool:
        return bool(self.bhoonidhi_username and self.bhoonidhi_password)

    def __repr__(self) -> str:
        """Safe repr that never shows credentials."""
        return (
            f"Settings(data_root={self.cloudremoval_data_root!r}, "
            f"bhoonidhi_user={'set' if self.bhoonidhi_username else 'unset'}, "
            f"hf_user={'set' if self.hf_username else 'unset'})"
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
