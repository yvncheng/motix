"""TOML 設定載入與驗證。

[settings]
interval_seconds = 60
cooldown_seconds = 600

[[events]]
url = "https://ticketplus.com.tw/activity/<32 碼>"
products = ["p000019937"]
"""
import tomllib
from dataclasses import dataclass, field

from motix.providers.urls import InvalidEventUrl, parse_event_url


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class EventConfig:
    url: str
    event_hex_id: str
    products: list[str]


@dataclass(frozen=True)
class Settings:
    interval_seconds: float = 60.0
    cooldown_seconds: float = 600.0
    max_backoff_seconds: float = 3600.0
    max_blocked: int = 5
    jitter: float = 0.1
    alert_after_failures: int = 5
    max_event_age_seconds: float = 1800.0  # 超過這個時間仍未送出的通知視為過期，不再補發


@dataclass(frozen=True)
class Config:
    events: list[EventConfig] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)


def parse_config(text: str) -> Config:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"設定檔格式錯誤: {e}") from e
    s = raw.get("settings", {})
    known = Settings.__dataclass_fields__.keys()
    unknown = set(s) - set(known)
    if unknown:
        raise ConfigError(f"未知的設定項目: {sorted(unknown)}")
    settings = Settings(**s)
    if settings.interval_seconds <= 0 or settings.cooldown_seconds < 0:
        raise ConfigError("interval_seconds 必須大於 0，cooldown_seconds 不可為負")
    if settings.max_event_age_seconds <= 0:
        raise ConfigError("max_event_age_seconds 必須大於 0")

    events = []
    for i, e in enumerate(raw.get("events", []), 1):
        url = e.get("url", "")
        try:
            hex_id = parse_event_url(url)
        except InvalidEventUrl as err:
            raise ConfigError(f"events[{i}] 網址無效: {err}") from err
        products = e.get("products")
        if (not isinstance(products, list) or not products
                or not all(isinstance(p, str) and p for p in products)):
            raise ConfigError(f"events[{i}] products 必須是非空的 productId 清單")
        events.append(EventConfig(url, hex_id, list(dict.fromkeys(products))))
    if not events:
        raise ConfigError("至少需要一個 [[events]]")
    return Config(events, settings)


def load_config(path: str) -> Config:
    with open(path, encoding="utf-8") as f:
        return parse_config(f.read())
