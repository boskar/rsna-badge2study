"""Application configuration loaded from environment variables and .env."""
from pathlib import Path
import re

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the web application, DICOM services and persistence."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="RSNA_BADGE2STUDY_",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_base_path: str = "/badge2study"
    database: Path = Path("data/rsna_badge2study.sqlite3")
    dicom_storage_directory: Path = Path("data/dicom")
    modality: str = "US"
    study_description: str = "Ultrasound"
    patient_sex: str = "O"
    mwl_host: str = "0.0.0.0"
    mwl_port: int = 11112
    mwl_ae_title: str = "BADGE2STUDY"
    scheduled_station_ae_title: str = "AE_Vscan_Air"
    study_stable_seconds: int = 30
    ai_enabled: bool = False
    ai_provider: str = "openai"
    ai_model: str = "gpt-5.6-sol"
    ai_api_key_file: Path = Path("/etc/rsna-badge2study/openai_api_key")
    ai_max_images: int = 100
    ai_max_image_dimension: int = 1600
    ai_request_timeout_seconds: int = 300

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

    @field_validator("patient_sex")
    @classmethod
    def validate_patient_sex(cls, value: str) -> str:
        """Validate Patient Sex using the DICOM-defined values."""
        normalized = value.strip().upper()
        if normalized not in {"M", "F", "O"}:
            raise ValueError("PATIENT_SEX must be M, F, or O (DICOM CS)")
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

    @field_validator("mwl_ae_title", "scheduled_station_ae_title")
    @classmethod
    def validate_ae_titles(cls, value: str, info) -> str:
        """Validate a DICOM AE title (1-16 characters)."""
        normalized = value.strip()
        if not normalized and info.field_name == "scheduled_station_ae_title":
            return "AE_Vscan_Air"
        if not normalized or len(normalized) > 16 or any(ord(c) < 32 for c in normalized):
            raise ValueError(f"{info.field_name.upper()} must contain 1-16 printable characters")
        return normalized


settings = Settings()
