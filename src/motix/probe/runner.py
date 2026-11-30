"""探測迴圈：固定間隔加 jitter、單一請求、連續 blocked 自動中止。"""
import random
import time
from datetime import datetime, timezone
from typing import Callable

from motix.probe.records import RecordWriter
from motix.providers.ticketplus import Observation, ProviderError, TicketPlusProvider

MIN_INTERVAL_SECONDS = 30.0


class ProbeConfigError(ValueError):
    pass


def validate_interval(interval: float) -> None:
    if interval < MIN_INTERVAL_SECONDS:
        raise ProbeConfigError(f"間隔不得低於 {MIN_INTERVAL_SECONDS:g} 秒（目前 {interval:g}）")


def _iso(ts: float | None = None) -> str:
    dt = datetime.now(timezone.utc) if ts is None else datetime.fromtimestamp(ts, timezone.utc)
    return dt.isoformat(timespec="seconds")


def run_probe(
    make_provider: Callable[[Callable[[Observation], None]], TicketPlusProvider],
    writer: RecordWriter,
    *,
    event_hex_id: str,
    product_ids: list[str],
    label: str,
    duration: float,
    interval: float = 60.0,
    jitter: float = 0.1,
    max_blocked: int = 3,
    egress_ip: str | None = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    rng: random.Random | None = None,
) -> str:
    """回傳結束原因。"""
    validate_interval(interval)
    rng = rng or random.Random()
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    seen: list[Observation] = []
    provider = make_provider(seen.append)
    writer.write({
        "type": "start", "label": label, "started_at": _iso(), "event": event_hex_id,
        "products": product_ids, "interval": interval, "jitter": jitter,
        "duration": duration, "max_blocked": max_blocked, "egress_ip": egress_ip,
    })

    def finish(reason: str, **extra) -> str:
        writer.write({"type": "end", "reason": reason, "ended_at": _iso(), **extra})
        return reason

    try:
        catalog = provider.fetch_catalog(event_hex_id)
        area_ids = []
        for pid in product_ids:
            p = catalog.product(pid)
            if p is None:
                return finish("setup_failed", error=f"目錄中找不到票種 {pid}")
            if p["ticketAreaId"] not in area_ids:
                area_ids.append(p["ticketAreaId"])
    except ProviderError as e:
        return finish("setup_failed", error=str(e))
    except KeyboardInterrupt:
        return finish("interrupted")

    started = clock()
    consecutive = 0
    n = 0
    try:
        while clock() - started < duration:
            seen.clear()
            result = provider.fetch_status(product_ids, area_ids)
            n += 1
            obs = seen[-1] if seen else None
            writer.write({
                "type": "request", "seq": n, "ts": _iso(),
                "status_code": obs.status_code if obs else None,
                "blocked": result.blocked,
                "success": result.ok,
                "elapsed_ms": round(obs.elapsed_ms, 1) if obs else None,
                "headers": obs.headers if obs else {},
                "error_type": (obs.error_type if obs else None) or (None if result.ok or result.blocked else result.error),
            })
            consecutive = consecutive + 1 if result.blocked else 0
            if consecutive >= max_blocked:
                return finish("aborted_blocked", consecutive_blocked=consecutive)
            delay = interval * (1 + rng.uniform(-jitter, jitter))
            sleep(max(0.0, min(delay, duration - (clock() - started))))
        return finish("completed", requests=n)
    except KeyboardInterrupt:
        return finish("interrupted", requests=n)
