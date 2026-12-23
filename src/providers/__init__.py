"""Model IDs look like '<provider>/<model>', for example 'ollama/qwen2.5:7b'."""

from src import config
from src.providers.base import Adapter, ProviderError
from src.providers.offline import MODELS, OfflineAdapter
from src.providers.ollama import OllamaAdapter

OFFLINE_IDS = [f"offline/{name}" for name in MODELS]


def split_id(model_id: str) -> tuple[str, str]:
    provider, _, model = model_id.partition("/")
    return provider, model


def default_adapters() -> dict[str, Adapter]:
    adapters: dict[str, Adapter] = {"offline": OfflineAdapter()}
    if not config.public_demo():
        adapters["ollama"] = OllamaAdapter(config.ollama_url(), config.ollama_models())
    return adapters


__all__ = ["OFFLINE_IDS", "Adapter", "ProviderError", "default_adapters", "split_id"]
