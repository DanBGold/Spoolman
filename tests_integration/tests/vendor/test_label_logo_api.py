"""Integration tests for the /label-logo API."""

import httpx

from ..conftest import URL

PNG = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="
)


def test_label_logo_add_list_delete_clears_vendor() -> None:
    result = httpx.post(f"{URL}/api/v1/label-logo", json={"name": "Mine", "data_url": PNG})
    result.raise_for_status()
    logo = result.json()
    assert logo["name"] == "Mine"
    assert logo["data_url"] == PNG
    assert any(item["id"] == logo["id"] for item in httpx.get(f"{URL}/api/v1/label-logo").json())

    vendor = httpx.post(
        f"{URL}/api/v1/vendor", json={"name": "Uses logo", "label_logo": logo["id"], "label_vendor_logo": logo["id"]}
    ).json()
    httpx.delete(f"{URL}/api/v1/label-logo/{logo['id']}").raise_for_status()
    assert all(item["id"] != logo["id"] for item in httpx.get(f"{URL}/api/v1/label-logo").json())
    # A vendor using a deleted logo is left with none.
    after = httpx.get(f"{URL}/api/v1/vendor/{vendor['id']}").json()
    assert "label_logo" not in after
    assert "label_vendor_logo" not in after
    httpx.delete(f"{URL}/api/v1/vendor/{vendor['id']}").raise_for_status()


def test_label_logo_rejects_non_images() -> None:
    assert (
        httpx.post(f"{URL}/api/v1/label-logo", json={"name": "x", "data_url": "data:text/html,hi"}).status_code == 400
    )
    assert httpx.post(f"{URL}/api/v1/label-logo", json={"name": "", "data_url": PNG}).status_code == 422
    assert httpx.delete(f"{URL}/api/v1/label-logo/nope").status_code == 404


def test_many_logos_fit() -> None:
    # The old single-setting storage refused once the logos together passed ~64 KB.
    big = "data:image/jpeg;base64," + "A" * 40000
    ids = []
    for i in range(5):
        result = httpx.post(f"{URL}/api/v1/label-logo", json={"name": f"Big {i}", "data_url": big})
        result.raise_for_status()
        ids.append(result.json()["id"])
    for logo_id in ids:
        httpx.delete(f"{URL}/api/v1/label-logo/{logo_id}").raise_for_status()


def test_label_logo_rename() -> None:
    logo = httpx.post(f"{URL}/api/v1/label-logo", json={"name": "Old", "data_url": PNG}).json()
    result = httpx.patch(f"{URL}/api/v1/label-logo/{logo['id']}", json={"name": "New name"})
    result.raise_for_status()
    assert result.json() == {**logo, "name": "New name"}
    assert any(item["name"] == "New name" for item in httpx.get(f"{URL}/api/v1/label-logo").json())
    assert httpx.patch(f"{URL}/api/v1/label-logo/{logo['id']}", json={"name": ""}).status_code == 422
    assert httpx.patch(f"{URL}/api/v1/label-logo/nope", json={"name": "x"}).status_code == 404
    httpx.delete(f"{URL}/api/v1/label-logo/{logo['id']}").raise_for_status()
