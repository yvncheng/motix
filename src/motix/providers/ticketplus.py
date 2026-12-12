"""Ticket Plus Provider：唯讀、低頻、不繞過快取。"""
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
import truststore

from motix.providers.models import ProductStatus, StatusResult, normalize_status

BASE_URL = "https://apis.ticketplus.com.tw/config/api/v1"
USER_AGENT = "motix-poc/0.1 (read-only research)"
TIMEOUT_SECONDS = 15.0
BLOCKED_HTTP = {403, 429}
BLOCKED_ERR_CODE = "110"


OBSERVED_HEADERS = ("x-cache", "age", "via", "cf-ray", "cache-control")


@dataclass(frozen=True)
class Observation:
    """單次請求的中繼資料；不含回應本文。"""
    status_code: int | None
    elapsed_ms: float
    headers: dict[str, str]
    error_type: str | None = None
    blocked: bool = False


class ProviderError(Exception):
    pass


class BlockedError(ProviderError):
    pass


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """使用作業系統信任庫，不關閉憑證驗證。"""
    verify = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.Client(
        verify=verify,
        timeout=TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        transport=transport,
    )


@dataclass
class Catalog:
    sessions: list[dict]
    areas: list[dict]
    products: list[dict]
    _by_product: dict[str, dict] = field(init=False, repr=False)

    def __post_init__(self):
        self._by_product = {p["productId"]: p for p in self.products}

    def product(self, product_id: str) -> dict | None:
        return self._by_product.get(product_id)

    def area_of(self, product_id: str) -> dict | None:
        p = self.product(product_id)
        if not p:
            return None
        return next((a for a in self.areas if a["ticketAreaId"] == p["ticketAreaId"]), None)

    def session_of(self, product_id: str) -> dict | None:
        p = self.product(product_id)
        if not p:
            return None
        return next((s for s in self.sessions if s["sessionId"] == p["sessionId"]), None)


class TicketPlusProvider:
    def __init__(self, client: httpx.Client | None = None,
                 observer: Callable[[Observation], None] | None = None):
        self._client = client or make_client()
        self._observer = observer

    def _notify(self, started: float, r: httpx.Response | None,
                error_type: str | None = None, blocked: bool = False) -> None:
        if self._observer is None:
            return
        headers = {}
        if r is not None:
            headers = {k: r.headers[k] for k in OBSERVED_HEADERS if k in r.headers}
        self._observer(Observation(
            status_code=r.status_code if r is not None else None,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            headers=headers, error_type=error_type, blocked=blocked,
        ))

    def _get_json(self, url: str) -> dict:
        started = time.perf_counter()
        try:
            r = self._client.get(url)
        except httpx.HTTPError as e:
            self._notify(started, None, error_type=type(e).__name__)
            raise ProviderError(f"請求失敗: {type(e).__name__}") from e
        if r.status_code in BLOCKED_HTTP:
            self._notify(started, r, blocked=True)
            raise BlockedError(f"HTTP {r.status_code}")
        if r.status_code != 200:
            self._notify(started, r, error_type=f"HTTP {r.status_code}")
            raise ProviderError(f"HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError as e:
            self._notify(started, r, error_type="InvalidJson")
            raise ProviderError("回應不是 JSON") from e
        code = data.get("errCode")
        if code == BLOCKED_ERR_CODE:
            self._notify(started, r, blocked=True)
            raise BlockedError(f"errCode {code}")
        self._notify(started, r, error_type=None if code in (None, "00") else f"errCode {code}")
        if code not in (None, "00"):
            raise ProviderError(f"errCode {code}: {data.get('errMsg', '')}")
        return data

    def fetch_catalog(self, event_hex_id: str) -> Catalog:
        parts = {}
        for key, name in (("sessions", "sessions"), ("ticketAreas", "ticketAreas"), ("products", "products")):
            data = self._get_json(f"{BASE_URL}/getS3?path=event/{event_hex_id}/{name}.json")
            if not isinstance(data.get(key), list):
                raise ProviderError(f"{name}.json 缺少 {key} 清單")
            parts[key] = data[key]
        return Catalog(parts["sessions"], parts["ticketAreas"], parts["products"])

    def fetch_status(self, product_ids: list[str], area_ids: list[str]) -> StatusResult:
        """單一請求；id 順序維持原樣，不打亂也不附加隨機參數。"""
        url = f"{BASE_URL}/get?productId={','.join(product_ids)}&ticketAreaId={','.join(area_ids)}&"
        try:
            data = self._get_json(url)
        except BlockedError as e:
            return StatusResult([], blocked=True, ok=False, error=str(e))
        except ProviderError as e:
            return StatusResult([], ok=False, error=str(e))
        products = (data.get("result") or {}).get("product")
        if not isinstance(products, list):
            return StatusResult([], ok=False, error="回應缺少 result.product")
        items = [
            ProductStatus(
                product_id=p["id"],
                area_id=p.get("ticketAreaId"),
                session_id=p.get("sessionId"),
                event_id=p.get("eventId"),
                status=normalize_status(p.get("status"), p.get("count")),
                count=p.get("count"),
                raw_status=p.get("status"),
            )
            for p in products
            if "id" in p
        ]
        return StatusResult(items)

    def is_lottery(self, plain_event_id: str) -> bool:
        data = self._get_json(f"{BASE_URL}/get?eventId={plain_event_id}&")
        events = (data.get("result") or {}).get("event")
        if isinstance(events, list):
            events = events[0] if events else None
        if not isinstance(events, dict):
            raise ProviderError(f"找不到活動設定: {plain_event_id}")
        campaign = events.get("campaign") or {}
        return bool(campaign.get("isLottery"))
