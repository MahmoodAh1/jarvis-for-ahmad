"""Typed application settings.

Every key in ``config/*.yaml`` maps onto a model here; unknown keys are
rejected (``extra="forbid"``) so config typos fail at boot with a readable
error instead of at feature-use time. Loading and layering live in
``loader.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

LogLevel = Literal["TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppInfoSettings(_Section):
    name: str = "Jarvis"
    profile: str = "default"
    debug: bool = False


class PathsSettings(_Section):
    data_dir: Path = Path("data")
    logs_dir: Path = Path("logs")
    plugins_dir: Path = Path("plugins")


class LoggingSettings(_Section):
    level: LogLevel = "INFO"
    console: bool = True
    file: bool = True
    rotation: str = "10 MB"
    retention: str = "14 days"


class ProviderSettings(_Section):
    kind: Literal["openai_compat", "anthropic", "gemini"]
    base_url: str | None = None
    api_key_env: str | None = None

    @model_validator(mode="after")
    def _openai_compat_needs_base_url(self) -> Self:
        if self.kind == "openai_compat" and not self.base_url:
            raise ValueError("providers with kind=openai_compat require base_url")
        return self


class RoleSettings(_Section):
    provider: str
    model: str
    fallbacks: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _fallbacks_are_provider_slash_model(self) -> Self:
        for ref in self.fallbacks:
            if "/" not in ref:
                raise ValueError(
                    f"fallback {ref!r} must be written as 'provider/model'"
                )
        return self


class RolesSettings(_Section):
    chat: RoleSettings
    fast: RoleSettings
    vision: RoleSettings


class LLMSettings(_Section):
    roles: RolesSettings
    providers: dict[str, ProviderSettings]
    cost_ceiling_per_day_usd: float = Field(default=1.0, ge=0)
    request_timeout_s: float = Field(default=60.0, gt=0)

    @model_validator(mode="after")
    def _roles_reference_known_providers(self) -> Self:
        for role_name in ("chat", "fast", "vision"):
            role: RoleSettings = getattr(self.roles, role_name)
            if role.provider not in self.providers:
                raise ValueError(
                    f"role {role_name!r} uses unknown provider {role.provider!r} "
                    f"(known: {', '.join(sorted(self.providers))})"
                )
            for ref in role.fallbacks:
                fallback_provider = ref.split("/", 1)[0]
                if fallback_provider not in self.providers:
                    raise ValueError(
                        f"role {role_name!r} fallback {ref!r} uses unknown provider"
                    )
        return self


class BrainSettings(_Section):
    max_tool_iterations: int = Field(default=8, ge=1, le=32)
    tool_timeout_s: float = Field(default=30.0, gt=0)
    max_history_messages: int = Field(default=40, ge=2)


class WakeSettings(_Section):
    engine: Literal["openwakeword", "porcupine"] = "openwakeword"
    words: list[str] = Field(
        default_factory=lambda: ["jarvis", "computer", "assistant"], min_length=1
    )
    sensitivity: float = Field(default=0.5, ge=0.0, le=1.0)


class STTSettings(_Section):
    engine: Literal["cartesia", "faster_whisper"] = "cartesia"
    model: str = "ink-whisper"
    language: str = "en"
    endpoint_silence_ms: int = Field(default=700, ge=100, le=5000)
    api_key_env: str = "CARTESIA_API_KEY"


class TTSSettings(_Section):
    engine: Literal["cartesia"] = "cartesia"
    model: str = "sonic-2"
    voice_id: str = ""
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    api_key_env: str = "CARTESIA_API_KEY"


class VoiceSettings(_Section):
    enabled: bool = True
    wake: WakeSettings = Field(default_factory=WakeSettings)
    stt: STTSettings = Field(default_factory=STTSettings)
    tts: TTSSettings = Field(default_factory=TTSSettings)


class RetrievalWeights(_Section):
    similarity: float = Field(default=0.5, ge=0, le=1)
    importance: float = Field(default=0.3, ge=0, le=1)
    recency: float = Field(default=0.2, ge=0, le=1)

    @model_validator(mode="after")
    def _sum_to_one(self) -> Self:
        total = self.similarity + self.importance + self.recency
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"retrieval weights must sum to 1.0, got {total}")
        return self


class DecayHalfLives(_Section):
    episodic_days: int = Field(default=14, ge=1)
    semantic_days: int = Field(default=90, ge=1)
    procedural_days: int = Field(default=180, ge=1)


class MemorySettings(_Section):
    enabled: bool = True
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    dedupe_similarity: float = Field(default=0.9, ge=0, le=1)
    consolidation_similarity: float = Field(default=0.82, ge=0, le=1)
    consolidation_min_cluster: int = Field(default=3, ge=2)
    retrieval_top_k: int = Field(default=6, ge=1, le=50)
    context_token_budget: int = Field(default=1200, ge=100)
    max_new_memories_per_turn: int = Field(default=5, ge=0)
    archive_threshold: float = Field(default=2.0, ge=0)
    weights: RetrievalWeights = Field(default_factory=RetrievalWeights)
    half_lives: DecayHalfLives = Field(default_factory=DecayHalfLives)


class SecuritySettings(_Section):
    confirm_medium_tier: bool = True
    confirmation_timeout_s: float = Field(default=60.0, gt=0)
    protected_paths: list[Path] = Field(
        default_factory=lambda: [
            Path("C:/Windows"),
            Path("C:/Program Files"),
            Path("C:/Program Files (x86)"),
        ]
    )
    blocked_commands: list[str] = Field(default_factory=list)
    allowed_apps: list[str] = Field(default_factory=list)


class AutomationSettings(_Section):
    enabled: bool = True
    shell_enabled: bool = True  # PowerShell/CMD execution (HIGH tier, still confirmed)
    shell_timeout_s: float = Field(default=30.0, gt=0)
    max_output_chars: int = Field(default=4000, ge=200)
    power_action_delay_s: int = Field(default=30, ge=0)  # grace before shutdown/restart


class AgentSettings(_Section):
    enabled: bool = True
    max_steps: int = Field(default=8, ge=1, le=32)
    max_cost_usd: float = Field(default=0.5, ge=0)
    timeout_s: float = Field(default=180.0, gt=0)
    planner_role: Literal["chat", "fast"] = "chat"


class VisionSettings(_Section):
    enabled: bool = True
    ocr_languages: list[str] = Field(default_factory=lambda: ["en"])
    max_llm_image_px: int = Field(
        default=1600, ge=256
    )  # longest side sent to the vision LLM


class PluginsSettings(_Section):
    enabled: bool = True
    auto_grant: bool = True  # grant each plugin the scopes its manifest requests
    disabled: list[str] = Field(default_factory=list)
    grants: dict[str, list[str]] = Field(
        default_factory=dict
    )  # used when auto_grant=false
    settings: dict[str, dict[str, object]] = Field(
        default_factory=dict
    )  # per-plugin config


class WebSettings(_Section):
    search_backend: Literal["ddgs", "tavily", "searxng"] = "ddgs"
    max_search_results: int = Field(default=6, ge=1, le=20)


class UISettings(_Section):
    enabled: bool = True
    theme: Literal["dark", "light"] = "dark"


class DatabaseSettings(_Section):
    sqlite_file: str = "jarvis-{profile}.db"
    chroma_dir: Path = Path("chroma")


class AppSettings(BaseSettings):
    """Root settings object; construct via ``loader.load_settings``."""

    model_config = SettingsConfigDict(
        extra="forbid",
        env_prefix="JARVIS_",
        env_nested_delimiter="__",
        nested_model_default_partial_update=True,
    )

    app: AppInfoSettings = Field(default_factory=AppInfoSettings)
    paths: PathsSettings = Field(default_factory=PathsSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    llm: LLMSettings
    brain: BrainSettings = Field(default_factory=BrainSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    automation: AutomationSettings = Field(default_factory=AutomationSettings)
    vision: VisionSettings = Field(default_factory=VisionSettings)
    agents: AgentSettings = Field(default_factory=AgentSettings)
    plugins: PluginsSettings = Field(default_factory=PluginsSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    ui: UISettings = Field(default_factory=UISettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Environment beats YAML (passed as init kwargs by the loader). The
        # loader loads .env into the process, so dotenv values arrive via
        # env_settings too.
        return (env_settings, init_settings)

    def sqlite_path(self) -> Path:
        return self.paths.data_dir / self.database.sqlite_file.format(
            profile=self.app.profile
        )

    def chroma_path(self) -> Path:
        d = self.database.chroma_dir
        return d if d.is_absolute() else self.paths.data_dir / d
