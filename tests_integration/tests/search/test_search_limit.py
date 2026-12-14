"""The search limit: 20 by default, more when asked (label designer pulls every match)."""

import uuid
from typing import Any

import httpx

from ..conftest import URL


def test_search_limit_default_and_large(random_filament: dict[str, Any]) -> None:
    location = f"LIM:{uuid.uuid4().hex[:6]}"
    ids = []
    for _ in range(25):
        result = httpx.post(f"{URL}/api/v1/spool", json={"filament_id": random_filament["id"], "location": location})
        result.raise_for_status()
        ids.append(result.json()["id"])
    try:
        default = httpx.get(f"{URL}/api/v1/search", params={"q": location}).json()
        assert len(default["spools"]) == 20

        large = httpx.get(f"{URL}/api/v1/search", params={"q": location, "limit": 1000}).json()
        assert sorted(s["spool"]["id"] if "spool" in s else s["id"] for s in large["spools"]) == sorted(ids)

        assert httpx.get(f"{URL}/api/v1/search", params={"q": location, "limit": 1001}).status_code == 422
    finally:
        for spool_id in ids:
            httpx.delete(f"{URL}/api/v1/spool/{spool_id}")
