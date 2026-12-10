"""HTTP-klient mot de fyra Research-tjänsterna (skrivskyddad, med enkel cache)."""
from __future__ import annotations

import time
from typing import Any

import httpx

from .config import Config

CACHE_TTL = 120  # sekunder


class ApiError(Exception):
    """Fel från API:t, med ett meddelande som går att visa för användaren."""


class ResearchClient:
    def __init__(self, config: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.config = config
        # Inloggningen skickas bara till den tjänst den är inställd för.
        self._auth = {
            name: httpx.BasicAuth(s.user, s.password) if s.has_auth else None
            for name, s in config.services.items()
        }
        self._http = httpx.AsyncClient(timeout=30, transport=transport)
        self._cache: dict[tuple, tuple[float, Any]] = {}

    @property
    def has_auth(self) -> bool:
        return self.config.has_auth

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get(self, service: str, path: str, **params: Any) -> Any:
        """GET mot en tjänst. Tomma parametrar utelämnas. Svar cachas en stund."""
        clean = {k: v for k, v in params.items() if v is not None and v != ""}
        key = (service, path, tuple(sorted((k, str(v)) for k, v in clean.items())))
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            return hit[1]

        url = f"{self.config.services[service].url}{path}"
        try:
            resp = await self._http.get(url, params=clean, auth=self._auth[service])
        except httpx.HTTPError as exc:
            raise ApiError(f"Kunde inte nå {service}: {exc.__class__.__name__}") from exc

        if resp.status_code in (401, 403):
            hint = (
                "Fel användarnamn/lösenord."
                if self._auth[service]
                else "Lägg in user och password i inställningsfilen."
            )
            raise ApiError(f"{service}{path} kräver inloggning (HTTP {resp.status_code}). {hint}")
        if resp.status_code == 404:
            raise ApiError(f"Hittades inte: {service}{path}")
        if resp.status_code >= 400:
            raise ApiError(f"{service}{path} svarade HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise ApiError(f"{service}{path} gav inte JSON") from exc

        self._cache[key] = (time.monotonic(), data)
        return data
