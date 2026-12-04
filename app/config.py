from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # "local" stores files on disk (no extra services needed),
    # "minio" stores them in the MinIO bucket.
    storage_backend: Literal["local", "minio"] = "local"
    local_storage_dir: Path = Path("data")

    minio_endpoint: str = "localhost:9000"
    minio_root_user: str = "minioadmin"
    minio_root_password: str = "minioadmin"
    minio_secure: bool = False
    minio_bucket: str = "books"

    # Parsing options
    max_upload_mb: int = 200
    extract_tables: bool = True
    # Pages whose text layer has fewer characters than this are OCR'd
    # (if Tesseract is installed).
    ocr_min_chars: int = 25
    ocr_language: str = "eng"
    ocr_dpi: int = 300


@lru_cache
def get_settings() -> Settings:
    return Settings()
