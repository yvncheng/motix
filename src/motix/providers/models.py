"""Provider 共用的正規化型別與狀態對應。"""
from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    AVAILABLE = "available"
    SOLD_OUT = "sold_out"
    NOT_STARTED = "not_started"
    ENDED = "ended"
    UNKNOWN = "unknown"


_PLATFORM_MAP = {
    "soldout": Status.SOLD_OUT,
    "pending": Status.NOT_STARTED,
    "over": Status.ENDED,
    "end": Status.ENDED,
}


def normalize_status(platform_status: str | None, count: int | None = None) -> Status:
    """onsale 且（count 有值時 count > 0）才算 available。"""
    if platform_status == "onsale":
        if count is not None and count <= 0:
            return Status.SOLD_OUT
        return Status.AVAILABLE
    return _PLATFORM_MAP.get(platform_status or "", Status.UNKNOWN)


@dataclass(frozen=True)
class ProductStatus:
    product_id: str
    area_id: str | None
    session_id: str | None
    event_id: str | None
    status: Status
    count: int | None = None
    raw_status: str | None = None  # 平台原始字串，unknown 告警時用來說明


@dataclass(frozen=True)
class StatusResult:
    items: list[ProductStatus]
    blocked: bool = False
    ok: bool = True
    error: str | None = None
