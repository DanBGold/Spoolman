"""Integration tests for the vendor label_logo field (logo for label QR codes)."""

import httpx

from ..conftest import URL


def test_label_logo_create_update_clear() -> None:
    result = httpx.post(f"{URL}/api/v1/vendor", json={"name": "Logo test", "label_logo": "spoolman"})
    result.raise_for_status()
    vendor = result.json()
    assert vendor["label_logo"] == "spoolman"

    result = httpx.patch(f"{URL}/api/v1/vendor/{vendor['id']}", json={"label_logo": "abc-123"})
    result.raise_for_status()
    assert result.json()["label_logo"] == "abc-123"

    # Other edits leave it alone, and it shows on the vendor's filaments too.
    assert httpx.patch(f"{URL}/api/v1/vendor/{vendor['id']}", json={"comment": "x"}).json()["label_logo"] == "abc-123"
    filament = httpx.post(
        f"{URL}/api/v1/filament",
        json={"name": "f", "vendor_id": vendor["id"], "density": 1.24, "diameter": 1.75},
    ).json()
    assert filament["vendor"]["label_logo"] == "abc-123"
    httpx.delete(f"{URL}/api/v1/filament/{filament['id']}").raise_for_status()

    # Null clears it; the API then omits the field.
    result = httpx.patch(f"{URL}/api/v1/vendor/{vendor['id']}", json={"label_logo": None})
    result.raise_for_status()
    assert "label_logo" not in result.json()

    httpx.delete(f"{URL}/api/v1/vendor/{vendor['id']}").raise_for_status()


def test_label_logo_optional() -> None:
    result = httpx.post(f"{URL}/api/v1/vendor", json={"name": "No logo"})
    result.raise_for_status()
    assert "label_logo" not in result.json()
    httpx.delete(f"{URL}/api/v1/vendor/{result.json()['id']}").raise_for_status()


def test_label_vendor_logo_separate_from_qr_logo() -> None:
    vendor = httpx.post(f"{URL}/api/v1/vendor", json={"name": "Two logos", "label_logo": "spoolman"}).json()
    result = httpx.patch(f"{URL}/api/v1/vendor/{vendor['id']}", json={"label_vendor_logo": "big-logo"})
    result.raise_for_status()
    assert result.json()["label_vendor_logo"] == "big-logo"
    assert result.json()["label_logo"] == "spoolman"
    result = httpx.patch(f"{URL}/api/v1/vendor/{vendor['id']}", json={"label_vendor_logo": None})
    assert "label_vendor_logo" not in result.json()
    assert result.json()["label_logo"] == "spoolman"
    httpx.delete(f"{URL}/api/v1/vendor/{vendor['id']}").raise_for_status()
