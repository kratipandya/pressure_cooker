from collections.abc import Callable, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from pressure_cooker.api.main import app
from pressure_cooker.api.routers.health import get_ollama_client
from pressure_cooker.config import Settings, get_settings

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def clean_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


def get_health(ollama: Handler) -> dict[str, object]:
    """Call /api/health with a fake Ollama, so tests never need the real one."""
    app.dependency_overrides[get_settings] = lambda: Settings(
        chat_model="chat:9b", embed_model="embed"
    )
    app.dependency_overrides[get_ollama_client] = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(ollama), base_url="http://ollama.test"
    )
    response = TestClient(app).get("/api/health")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def with_models(*names: str) -> Handler:
    return lambda _: httpx.Response(200, json={"models": [{"name": name} for name in names]})


def refuse_connection(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


def test_all_models_ready() -> None:
    # Ollama lists untagged models as ":latest"; that must still count as installed.
    assert get_health(with_models("chat:9b", "embed:latest")) == {
        "api": "ok",
        "ollama": {"reachable": True, "missing_models": []},
    }


def test_reports_missing_models() -> None:
    # A different size of the same model doesn't count.
    assert get_health(with_models("chat:4b"))["ollama"] == {
        "reachable": True,
        "missing_models": ["chat:9b", "embed"],
    }


@pytest.mark.parametrize(
    "ollama",
    [
        refuse_connection,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(200, text="not json"),
    ],
    ids=["not running", "server error", "unexpected reply"],
)
def test_api_stays_up_when_ollama_is_not_usable(ollama: Handler) -> None:
    assert get_health(ollama) == {
        "api": "ok",
        "ollama": {"reachable": False, "missing_models": []},
    }
