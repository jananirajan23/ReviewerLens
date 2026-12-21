"""Platform settings: auth, sessions and report storage.

Kept apart from ``app.core.config`` so the Phase 1 settings object stays
untouched. Values come from the environment or backend/.env.
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import settings as core_settings

MIN_SECRET_LENGTH = 32


class PlatformSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore",
    )

    auth_jwt_secret: str = ""
    auth_jwt_kid: str = "k1"
    # Previous key, accepted for verification only while old access tokens
    # age out after a rotation (design §10.1).
    auth_jwt_previous_secret: str = ""
    auth_jwt_previous_kid: str = ""
    access_token_ttl_sec: int = 15 * 60
    refresh_token_ttl_sec: int = 7 * 24 * 3600

    report_storage_root: str = "report_storage"
    # How long one background review may wait, in total, for LLM rate limits.
    llm_rate_limit_wait_sec: float = 15 * 60
    # The same for looking up the cited papers.
    metadata_wait_sec: float = 30
    # The single-agent Phase 1 endpoints carry no authentication.
    standalone_tools_enabled: bool = True

    @property
    def is_production(self) -> bool:
        return core_settings.app_env == "production"

    def verify_keys(self) -> dict[str, str]:
        keys = {self.auth_jwt_kid: self.auth_jwt_secret}
        if self.auth_jwt_previous_kid and self.auth_jwt_previous_secret:
            keys.setdefault(self.auth_jwt_previous_kid, self.auth_jwt_previous_secret)
        return keys

    def validate_for_startup(self) -> None:
        if len(self.auth_jwt_secret) < MIN_SECRET_LENGTH:
            raise RuntimeError(
                f"AUTH_JWT_SECRET must be set to at least {MIN_SECRET_LENGTH} "
                "characters (environment or backend/.env)."
            )


platform_settings = PlatformSettings()
