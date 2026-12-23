"""Par défaut, tous les tests sont hors ligne, même si les variables proxy sont absentes."""

import httpx
import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def no_external_network(self, request):
        raise AssertionError(f"Accès réseau imprévu vers {request.url.host}")

    async def fake_public_host(url):
        return None

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_external_network)
    monkeypatch.setattr("dataaudit.network.validate_host", fake_public_host)
