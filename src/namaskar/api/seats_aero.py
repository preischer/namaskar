"""Seats.aero Partner API client."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import httpx

BASE_URL = "https://seats.aero/partnerapi"

CABIN_MAP = {
    "economy": "economy",
    "Y": "economy",
    "premium-economy": "premium-economy",
    "W": "premium-economy",
    "business": "business",
    "J": "business",
    "first": "first",
    "F": "first",
}


class SeatsAeroError(Exception):
    def __init__(self, status: int, body: str) -> None:
        self.status = status
        super().__init__(f"Seats.aero API error {status}: {body}")


class SeatsAeroClient:
    """Thin wrapper around the Seats.aero Partner API."""

    def __init__(self, api_key: str | None = None) -> None:
        key = api_key or os.environ.get("SEATS_AERO_API_KEY")
        if not key:
            raise ValueError(
                "SEATS_AERO_API_KEY is required. "
                "Set it in your .env file or as an environment variable."
            )
        self._headers = {
            "Partner-Authorization": key,
            "Accept": "application/json",
        }
        self._client = httpx.Client(
            base_url=BASE_URL,
            headers=self._headers,
            timeout=30,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SeatsAeroClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        resp = self._client.get(path, params={k: v for k, v in params.items() if v is not None})
        if resp.status_code != 200:
            raise SeatsAeroError(resp.status_code, resp.text[:500])
        return resp.json()

    def search_availability(
        self,
        origin: str,
        destination: str,
        start_date: date | str,
        end_date: date | str,
        cabin: str = "business",
        take: int = 50,
        skip: int = 0,
    ) -> dict[str, Any]:
        """Search award availability between two airports.

        Args:
            origin: IATA origin airport code (e.g. "JFK")
            destination: IATA destination airport code (e.g. "LHR")
            start_date: Search window start
            end_date: Search window end
            cabin: economy | premium-economy | business | first
            take: Number of results to return (max 50)
            skip: Pagination offset
        """
        cabin_slug = CABIN_MAP.get(cabin, cabin)
        return self._get(
            "/availability",
            {
                "origin_airport": origin.upper(),
                "destination_airport": destination.upper(),
                "start_date": str(start_date),
                "end_date": str(end_date),
                "cabin": cabin_slug,
                "take": take,
                "skip": skip,
            },
        )

    def get_cached_flights(
        self,
        origin: str,
        destination: str,
        cabin: str = "business",
    ) -> dict[str, Any]:
        """Return recently cached availability for a route (faster, no date range needed)."""
        cabin_slug = CABIN_MAP.get(cabin, cabin)
        return self._get(
            "/cached",
            {
                "origin_airport": origin.upper(),
                "destination_airport": destination.upper(),
                "cabin": cabin_slug,
            },
        )

    def list_routes(self, source: str | None = None) -> dict[str, Any]:
        """List available routes, optionally filtered by mileage program source."""
        return self._get("/routes", {"source": source})
