from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Supabase ---
    supabase_url: str
    supabase_publishable_key: str
    supabase_secret_key: SecretStr

    # --- App ---
    app_env: str = "local"
    cors_origins: str = "http://localhost:8000"
    log_level: str = "INFO"
    # Password shared by the demo accounts created by scripts/seed_demo.py.
    # Local demo buttons use this value to fill both login fields.
    demo_password: SecretStr | None = None

    @property
    def is_local(self) -> bool:
        return self.app_env.lower() == "local"

    # --- AI provider (any OpenAI-compatible endpoint; default NVIDIA NIM) ---
    ai_base_url: str = "https://integrate.api.nvidia.com/v1"
    ai_api_key: SecretStr | None = None

    @field_validator("ai_api_key", mode="before")
    @classmethod
    def optional_provider_key(cls, value):
        return None if value == "" else value

    ai_default_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    ai_timeout_seconds: float = Field(default=30.0, gt=0)
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    ai_max_output_tokens: int = Field(default=512, gt=0, le=8192)
    ai_temperature: float = Field(default=0.3, ge=0, le=2)
    # Reasoning models spend tokens "thinking" before answering; off by default
    # for short school texts (faster, cheaper). Sent as chat_template_kwargs.
    ai_disable_thinking: bool = True

    # --- AI gateway ---
    ai_max_input_chars: int = Field(default=8000, gt=0)
    ai_cache_ttl_seconds: float = Field(default=300, gt=0)
    ai_limits_cache_ttl_seconds: float = Field(default=30, gt=0)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
