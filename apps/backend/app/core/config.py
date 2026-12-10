from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    secret_key: str = "change-me"
    session_ttl_minutes: int = 480
    cors_origins: str = "http://localhost:3000"

    database_url: str = "postgresql+psycopg://legacyintel:legacyintel@localhost:5432/legacyintel"
    redis_url: str = "redis://localhost:6379/0"

    storage_root: str = "./data/storage"
    knowledge_root: str = "../../knowledge"
    max_upload_mb: int = 512
    max_archive_expanded_mb: int = 2048
    max_archive_files: int = 200_000
    temp_retention_hours: int = 1

    ai_enabled: bool = False
    ai_allow_external_transmission: bool = False
    openai_api_key: str = ""
    openai_model: str = ""
    openai_embedding_model: str = ""

    nvd_api_key: str = ""
    endoflife_api_base: str = "https://endoflife.date/api"
    osv_api_base: str = "https://api.osv.dev"
    cisa_kev_url: str = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
    epss_url: str = "https://epss.cyentia.com/epss_scores-current.csv.gz"

    syft_bin: str = "syft"
    grype_bin: str = "grype"
    trivy_bin: str = "trivy"
    scanner_timeout_seconds: int = 900
    git_import_allowed_hosts: str = "github.com,gitlab.com"


@lru_cache
def get_settings() -> Settings:
    return Settings()
