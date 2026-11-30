import json
from pathlib import Path

from motix.providers.contract import check_catalog, check_status_payload

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_recorded_catalog_matches_contract():
    parts = {k: load(f"{k}.json") for k in ("sessions", "ticketAreas", "products")}
    assert check_catalog(parts) == []


def test_recorded_status_matches_contract():
    assert check_status_payload(load("status.json")) == []


def test_missing_status_field_is_named():
    payload = load("status.json")
    del payload["result"]["product"][0]["ticketAreaId"]
    assert check_status_payload(payload) == ["result.product.ticketAreaId"]


def test_missing_catalog_field_is_named():
    parts = {k: load(f"{k}.json") for k in ("sessions", "ticketAreas", "products")}
    del parts["products"]["products"][0]["productId"]
    assert check_catalog(parts) == ["products.productId"]
