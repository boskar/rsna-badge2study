"""Application configuration loaded from environment variables and .env."""
from pathlib import Path
import re
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Runtime settings for the web application and local persistence."""
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="RSNA_BADGE2STUDY_",
        env_file_encoding="utf-8", extra="ignore",
    )
    app_base_path: str = "/badge2study"
    database: Path = Path("data/rsna_badge2study.sqlite3")
    modality: str = "US"

    @field_validator("app_base_path")
    @classmethod
    def normalize_app_base_path(cls, value: str) -> str:
        """Normalize a URL path prefix to either an empty string or /segment/... form."""
        value = value.strip()
        if not value or value == "/":
            return ""
        normalized = "/" + value.strip("/")
        if "?" in normalized or "#" in normalized:
            raise ValueError("APP_BASE_PATH must be a URL path, not a query or fragment")
        return normalized

    @field_validator("modality")
    @classmethod
    def validate_modality(cls, value: str) -> str:
        """Validate a DICOM Modality value (VR CS)."""
        normalized = value.strip().upper()
        if not normalized or len(normalized) > 16 or not re.fullmatch(r"[A-Z0-9 _]+", normalized):
            raise ValueError("MODALITY must be a valid DICOM CS value of 1-16 characters")
        return normalized

settings = Settings()
