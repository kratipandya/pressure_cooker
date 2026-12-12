"""Ollama wrapper. For now it only checks health; chat and embeddings come later."""

import httpx
from pydantic import BaseModel, ValidationError


class OllamaHealth(BaseModel):
    reachable: bool
    missing_models: list[str] = []


class _Model(BaseModel):
    name: str


class _TagsResponse(BaseModel):
    models: list[_Model]


def _with_tag(model: str) -> str:
    """Ollama treats a name without a tag as `:latest`."""
    return model if ":" in model else f"{model}:latest"


async def check_ollama(client: httpx.AsyncClient, required_models: list[str]) -> OllamaHealth:
    """Report whether Ollama answers, and which required models aren't downloaded."""
    try:
        response = await client.get("/api/tags")
        response.raise_for_status()
        tags = _TagsResponse.model_validate_json(response.content)
    except (httpx.HTTPError, ValidationError):
        return OllamaHealth(reachable=False)

    installed = {_with_tag(model.name) for model in tags.models}
    missing = [model for model in required_models if _with_tag(model) not in installed]
    return OllamaHealth(reachable=True, missing_models=missing)
