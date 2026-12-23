from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    cache_ttl_seconds: int = 3600
    cache_path: str = "space_monitor_cache.db"
    asteroid_weight: float = 1.5
    flare_weight: float = 1.0
    geomagnetic_weight: float = 1.5
    distance_weight: float = 2.0
    cors_origins: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
