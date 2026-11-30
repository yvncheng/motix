"""彙整與判定：單檔報告、多檔對照。"""
import math
from collections import Counter
from dataclasses import dataclass

from motix.probe.records import read_records

PASS, SUSPICIOUS, FAIL = "通過", "可疑", "失敗"


@dataclass(frozen=True)
class Thresholds:
    pass_success: float = 0.99
    fail_success: float = 0.95
    env_diff_points: float = 5.0


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def summarize(records: list[dict], th: Thresholds = Thresholds()) -> dict:
    start = next((r for r in records if r["type"] == "start"), {})
    end = next((r for r in records if r["type"] == "end"), None)
    reqs = [r for r in records if r["type"] == "request"]
    total = len(reqs)
    ok = sum(1 for r in reqs if r["success"])
    blocked = [r for r in reqs if r["blocked"]]
    rate = ok / total if total else 0.0
    elapsed = [r["elapsed_ms"] for r in reqs if r.get("elapsed_ms") is not None]
    cache = Counter(r["headers"].get("x-cache", "(無)") for r in reqs)
    aborted = end is not None and end["reason"] == "aborted_blocked"

    if aborted or rate < th.fail_success or total == 0:
        verdict = FAIL
    elif blocked or rate < th.pass_success:
        verdict = SUSPICIOUS
    else:
        verdict = PASS
    return {
        "label": start.get("label", "?"),
        "egress_ip": start.get("egress_ip"),
        "end_reason": end["reason"] if end else "incomplete",
        "total": total,
        "success_rate": rate,
        "blocked": len(blocked),
        "blocked_at": [r["ts"] for r in blocked],
        "status_codes": dict(Counter(str(r["status_code"]) for r in reqs)),
        "p50_ms": percentile(elapsed, 50),
        "p95_ms": percentile(elapsed, 95),
        "cache": dict(cache),
        "verdict": verdict,
    }


def compare(summaries: list[dict], th: Thresholds = Thresholds()) -> list[str]:
    """第一份視為基準（本機）；其餘成功率差距超過門檻者標示環境差異。"""
    notes = []
    base = summaries[0]
    for s in summaries[1:]:
        gap = (base["success_rate"] - s["success_rate"]) * 100
        if abs(gap) > th.env_diff_points:
            notes.append(f"環境差異: {s['label']} 相較 {base['label']} 成功率差 {gap:+.1f} 個百分點")
    return notes


def _fmt(v) -> str:
    return "-" if v is None else f"{v:g}"


def render(summaries: list[dict], notes: list[str] | None = None) -> str:
    rows = [
        ("環境", lambda s: s["label"]),
        ("結束原因", lambda s: s["end_reason"]),
        ("請求總數", lambda s: str(s["total"])),
        ("成功率", lambda s: f"{s['success_rate'] * 100:.1f}%"),
        ("blocked 次數", lambda s: str(s["blocked"])),
        ("狀態碼", lambda s: ", ".join(f"{k}x{v}" for k, v in sorted(s["status_codes"].items()))),
        ("耗時 p50/p95 ms", lambda s: f"{_fmt(s['p50_ms'])}/{_fmt(s['p95_ms'])}"),
        ("X-Cache", lambda s: ", ".join(f"{k}x{v}" for k, v in sorted(s["cache"].items()))),
        ("判定", lambda s: s["verdict"]),
    ]
    lines = []
    for name, fn in rows:
        lines.append(f"{name:<16}" + " | ".join(fn(s) for s in summaries))
    for s in summaries:
        if s["blocked_at"]:
            lines.append(f"{s['label']} blocked 時間: " + ", ".join(s["blocked_at"]))
    lines.extend(notes or [])
    lines.append("限制: 24 小時結果僅代表該時段與該出口 IP，不保證日後不被限流。")
    return "\n".join(lines)


def report_files(paths: list[str], th: Thresholds = Thresholds()) -> str:
    summaries = [summarize(read_records(p), th) for p in paths]
    return render(summaries, compare(summaries, th) if len(summaries) > 1 else [])
