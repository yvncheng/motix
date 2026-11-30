"""Contract 檢查：確認平台回應仍具備我們依賴的欄位。"""

_CATALOG_REQUIRED = {
    "sessions": ("sessionId",),
    "ticketAreas": ("ticketAreaId", "sessionId"),
    "products": ("productId", "ticketAreaId", "sessionId"),
}
_STATUS_PRODUCT_REQUIRED = ("id", "status", "ticketAreaId", "eventId", "sessionId")


def _missing(items: list[dict], required: tuple[str, ...], where: str) -> list[str]:
    if not items:
        return [f"{where}: 清單為空"]
    out = []
    for field in required:
        if any(field not in it for it in items):
            out.append(f"{where}.{field}")
    return out


def check_catalog(parts: dict[str, dict]) -> list[str]:
    """parts: {'sessions': payload, 'ticketAreas': payload, 'products': payload}。回傳缺少的欄位。"""
    problems: list[str] = []
    for key, required in _CATALOG_REQUIRED.items():
        items = (parts.get(key) or {}).get(key)
        if not isinstance(items, list):
            problems.append(f"{key}: 缺少清單")
            continue
        problems += _missing(items, required, key)
    return problems


def check_status_payload(payload: dict) -> list[str]:
    products = (payload.get("result") or {}).get("product")
    if not isinstance(products, list):
        return ["result.product"]
    return _missing(products, _STATUS_PRODUCT_REQUIRED, "result.product")
