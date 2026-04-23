"""
Mutable runtime configuration.

Settings in config.py are loaded once at startup from .env and are immutable.
This module holds values that can be changed at runtime (e.g. via the admin panel)
without restarting the server.
"""

from app.core.config import settings


class RuntimeConfig:
    def __init__(self) -> None:
        self.llm_model: str = settings.ollama_llm_model
        self.embed_model: str = settings.ollama_embed_model


# Singleton — import and use directly
runtime = RuntimeConfig()
