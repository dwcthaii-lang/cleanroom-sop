from .base import Image, ProviderError  # noqa: F401


def get_provider(settings: dict):
    name = settings.get("provider", "gemini")
    if name == "mock":
        from .mock import MockProvider
        return MockProvider(settings)
    from .gemini import GeminiProvider
    return GeminiProvider(settings)
