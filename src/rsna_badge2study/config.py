"""Application configuration loaded from environment variables and .env."""
from pathlib import Path
import re
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Runtime settings for the web application, DICOM services and persistence."""
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="RSNA_BADGE2STUDY_",
        env_file_encoding="utf-8", extra="ignore",
    )
    app_base_path: str = "/badge2study"
    database: Path = Path("data/rsna_badge2study.sqlite3")
    modality: str = "US"
    study_description: str = "Ultrasound"
    mwl_host: str = "0.0.0.0"
    mwl_port: int = 11112
    mwl_ae_title: str = "BADGE2STUDY"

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

    @field_validator("study_description")
    @classmethod
    def validate_study_description(cls, value: str) -> str:
        """Validate a DICOM LO description (maximum 64 characters)."""
        normalized = value.strip()
        if not normalized or len(normalized) > 64:
            raise ValueError("STUDY_DESCRIPTION must contain 1-64 characters (DICOM LO)")
        if any(ord(char) < 32 for char in normalized):
            raise ValueError("STUDY_DESCRIPTION must not contain control characters")
        return normalized

    @field_validator("mwl_port")
    @classmethod
    def validate_mwl_port(cls, value: int) -> int:
        """Validate a TCP port number."""
        if not 1 <= value <= 65535:
            raise ValueError("MWL_PORT must be between 1 and 65535")
        return value

    @field_validator("mwl_ae_title")
    @classmethod
    def validate_mwl_ae_title(cls, value: str) -> str:
        """Validate a DICOM AE title (1-16 characters)."""
        normalized = value.strip()
        if not normalized or len(normalized) > 16 or any(ord(c) < 32 for c in normalized):
            raise ValueError("MWL_AE_TITLE must contain 1-16 printable characters")
        return normalized

settings = Settings()
