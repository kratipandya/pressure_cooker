"""Is the API up, and is the local LLM ready?"""

from collections.abc import AsyncIterator
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from pressure_cooker.config import Settings, get_settings
from pressure_cooker.llm.client import OllamaHealth, check_ollama

router = APIRouter(tags=["health"])

SettingsDep = Annotated[Settings, Depends(get_settings)]


class Health(BaseModel):
    api: Literal["ok"] = "ok"
    ollama: OllamaHealth


async def get_ollama_client(settings: SettingsDep) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=settings.ollama_base_url, timeout=2.0) as client:
        yield client


@router.get("/health")
async def health(
    settings: SettingsDep,
    client: Annotated[httpx.AsyncClient, Depends(get_ollama_client)],
) -> Health:
    required = [settings.chat_model, settings.embed_model]
    return Health(ollama=await check_ollama(client, required))
