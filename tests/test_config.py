"""Configuration tests."""

from rsna_badge2study.config import Settings


def test_base_path_is_normalized() -> None:
    settings = Settings(_env_file=None, app_base_path="badge2study/")
    assert settings.app_base_path == "/badge2study"


def test_root_base_path_is_empty() -> None:
    settings = Settings(_env_file=None, app_base_path="/")
    assert settings.app_base_path == ""
