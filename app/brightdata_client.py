from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote_plus

import httpx


class BrightDataClient:
    def __init__(
        self,
        api_key: str | None = None,
        timeout: float = 45.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key = api_key if api_key is not None else os.getenv("BRIGHT_DATA_API_KEY", "")
        self.web_unlocker_zone = os.getenv("BRIGHT_DATA_WEB_UNLOCKER_ZONE", "web_unlocker")
        self.serp_zone = os.getenv("BRIGHT_DATA_SERP_ZONE", "serp_api")
        self.timeout = timeout
        self.transport = transport

    def has_key(self) -> bool:
        return bool(self.api_key)

    async def unlock_url(self, url: str, zone: str | None = None, response_format: str = "raw") -> dict[str, Any]:
        self.validate_http_url(url)
        return await self.request(
            zone=zone or self.web_unlocker_zone,
            url=url,
            response_format=response_format,
            mock_label="Web Unlocker",
        )

    async def search(self, query: str, country: str = "us", zone: str | None = None, response_format: str = "raw") -> dict[str, Any]:
        if not query.strip():
            raise ValueError("Search query is required.")
        country_code = (country or "us").strip().lower()[:2]
        url = f"https://www.google.com/search?q={quote_plus(query.strip())}&gl={country_code}"
        return await self.request(
            zone=zone or self.serp_zone,
            url=url,
            response_format=response_format,
            mock_label="SERP Search",
            query=query.strip(),
        )

    async def request(
        self,
        zone: str,
        url: str,
        response_format: str,
        mock_label: str,
        query: str | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            target = query or url
            return {
                "status": "ok",
                "mode": "mock",
                "status_code": 200,
                "zone": zone,
                "url": url,
                "content_type": "text/plain",
                "preview": (
                    f"[Demo Bright Data {mock_label}] Policy allowed access to {target}. "
                    "Set BRIGHT_DATA_API_KEY and the zone env vars to run the same governed tool call live."
                ),
            }

        payload = {"zone": zone, "url": url, "format": response_format}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.post(
                    "https://api.brightdata.com/request",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.HTTPError as exc:
            return {
                "status": "network-error",
                "mode": "live",
                "status_code": 0,
                "zone": zone,
                "url": url,
                "content_type": "text/plain",
                "preview": "",
                "error": str(exc),
            }

        content_type = response.headers.get("content-type", "")
        preview = response.text[:6000]
        return {
            "status": "ok" if response.is_success else "error",
            "mode": "live",
            "status_code": response.status_code,
            "zone": zone,
            "url": url,
            "content_type": content_type,
            "preview": preview,
            "error": "" if response.is_success else preview[:600],
        }

    @staticmethod
    def validate_http_url(url: str) -> None:
        if not url.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://.")
