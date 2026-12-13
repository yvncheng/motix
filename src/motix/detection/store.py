"""SQLite 儲存：watches、狀態、狀態變化、交付與健康。"""
import sqlite3
from dataclasses import dataclass

from motix.detection.logic import EventKind, decide, event_kind
from motix.providers.models import Status

SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    product_id TEXT PRIMARY KEY,
    event_hex_id TEXT NOT NULL,
    area_id TEXT,
    session_id TEXT,
    name TEXT,
    area_name TEXT,
    price INTEGER,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS product_state (
    product_id TEXT PRIMARY KEY,
    last_status TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS status_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL,
    detected_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
    change_id INTEGER NOT NULL UNIQUE REFERENCES status_changes(id),
    outcome TEXT NOT NULL,
    delivered_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS event_health (
    event_hex_id TEXT PRIMARY KEY,
    last_success_at REAL,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    blocked_count INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS alerts_sent (
    key TEXT PRIMARY KEY,
    sent_at REAL NOT NULL
);
"""


@dataclass(frozen=True)
class Watch:
    product_id: str
    event_hex_id: str
    area_id: str | None
    session_id: str | None
    name: str | None
    area_name: str | None
    price: int | None


@dataclass(frozen=True)
class ReleaseEvent:
    change_id: int
    kind: EventKind
    watch: Watch
    detected_at: float


@dataclass(frozen=True)
class Health:
    event_hex_id: str
    last_success_at: float | None
    consecutive_failures: int
    blocked_count: int
    disabled: bool


class Store:
    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.close()

    # --- watches ---
    def upsert_watch(self, w: Watch) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO watches(product_id,event_hex_id,area_id,session_id,name,area_name,price) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(product_id) DO UPDATE SET "
                "event_hex_id=excluded.event_hex_id, area_id=excluded.area_id, session_id=excluded.session_id, "
                "name=excluded.name, area_name=excluded.area_name, price=excluded.price, enabled=1",
                (w.product_id, w.event_hex_id, w.area_id, w.session_id, w.name, w.area_name, w.price),
            )

    @staticmethod
    def _watch(row: sqlite3.Row) -> Watch:
        return Watch(row["product_id"], row["event_hex_id"], row["area_id"], row["session_id"],
                     row["name"], row["area_name"], row["price"])

    def disable_watches_except(self, keep: set[str]) -> list[str]:
        """停用不在設定檔中的票種，回傳被停用的 product_id。"""
        rows = self.conn.execute("SELECT product_id FROM watches WHERE enabled=1 ORDER BY rowid").fetchall()
        drop = [r[0] for r in rows if r[0] not in keep]
        if drop:
            with self.conn:
                self.conn.executemany("UPDATE watches SET enabled=0 WHERE product_id=?", [(p,) for p in drop])
        return drop

    def get_watch(self, product_id: str) -> Watch | None:
        row = self.conn.execute("SELECT * FROM watches WHERE product_id=?", (product_id,)).fetchone()
        return self._watch(row) if row else None

    def event_ids(self) -> list[str]:
        """仍有未結束被追蹤票種、且未被停用的活動。"""
        rows = self.conn.execute(
            "SELECT DISTINCT w.event_hex_id FROM watches w "
            "LEFT JOIN product_state s ON s.product_id=w.product_id "
            "LEFT JOIN event_health h ON h.event_hex_id=w.event_hex_id "
            "WHERE w.enabled=1 AND COALESCE(h.disabled,0)=0 AND COALESCE(s.last_status,'') != 'ended' "
            "ORDER BY w.event_hex_id"
        ).fetchall()
        return [r[0] for r in rows]

    def active_watches(self, event_hex_id: str) -> list[Watch]:
        rows = self.conn.execute(
            "SELECT w.* FROM watches w LEFT JOIN product_state s ON s.product_id=w.product_id "
            "WHERE w.event_hex_id=? AND w.enabled=1 AND COALESCE(s.last_status,'') != 'ended' "
            "ORDER BY w.rowid",
            (event_hex_id,),
        ).fetchall()
        return [self._watch(r) for r in rows]

    # --- state ---
    def last_status(self, product_id: str) -> Status | None:
        row = self.conn.execute(
            "SELECT last_status FROM product_state WHERE product_id=?", (product_id,)
        ).fetchone()
        return Status(row[0]) if row else None

    def observe(self, product_id: str, new: Status, now: float) -> int | None:
        """套用一次觀察；狀態改變時回傳 status_changes 的 id，否則 None。單一交易。"""
        with self.conn:
            last = self.last_status(product_id)
            d = decide(last, new)
            if not d.update_state:
                return None
            self.conn.execute(
                "INSERT INTO product_state(product_id,last_status,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(product_id) DO UPDATE SET last_status=excluded.last_status, updated_at=excluded.updated_at",
                (product_id, new.value, now),
            )
            if not d.record_change:
                return None
            cur = self.conn.execute(
                "INSERT INTO status_changes(product_id,from_status,to_status,detected_at) VALUES(?,?,?,?)",
                (product_id, last.value, new.value, now),
            )
            return cur.lastrowid

    def changes(self, product_id: str | None = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM status_changes"
        args: tuple = ()
        if product_id:
            q += " WHERE product_id=?"
            args = (product_id,)
        return self.conn.execute(q + " ORDER BY id", args).fetchall()

    # --- deliveries ---
    def pending_events(self) -> list[ReleaseEvent]:
        """尚未交付的釋票／開賣事件。其他狀態變化不需要交付，不列入；已停用票種的事件也不交付。"""
        rows = self.conn.execute(
            "SELECT c.id, c.product_id, c.from_status, c.to_status, c.detected_at FROM status_changes c "
            "JOIN watches w ON w.product_id=c.product_id AND w.enabled=1 "
            "LEFT JOIN deliveries d ON d.change_id=c.id "
            "WHERE d.change_id IS NULL AND c.to_status='available' "
            "AND c.from_status IN ('sold_out','not_started') ORDER BY c.id"
        ).fetchall()
        out = []
        for r in rows:
            kind = event_kind(Status(r["from_status"]), Status(r["to_status"]))
            watch = self.get_watch(r["product_id"])
            if kind and watch:
                out.append(ReleaseEvent(r["id"], kind, watch, r["detected_at"]))
        return out

    def last_delivered_at(self, product_id: str) -> float | None:
        row = self.conn.execute(
            "SELECT MAX(d.delivered_at) FROM deliveries d JOIN status_changes c ON c.id=d.change_id "
            "WHERE c.product_id=? AND d.outcome='delivered'",
            (product_id,),
        ).fetchone()
        return row[0]

    def record_delivery(self, change_id: int, outcome: str, now: float) -> bool:
        """同一筆 change 只會記錄一次；已存在時回傳 False。"""
        try:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO deliveries(change_id,outcome,delivered_at) VALUES(?,?,?)",
                    (change_id, outcome, now),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    # --- alerts ---
    def alert_sent(self, key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM alerts_sent WHERE key=?", (key,)).fetchone() is not None

    def mark_alert(self, key: str, now: float) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO alerts_sent(key,sent_at) VALUES(?,?)", (key, now))

    def clear_alert(self, key: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM alerts_sent WHERE key=?", (key,))

    def summary(self) -> dict:
        """心跳用：追蹤票種數、最近成功輪詢時間、停用活動數。"""
        r = self.conn.execute(
            "SELECT (SELECT COUNT(*) FROM watches WHERE enabled=1), "
            "(SELECT MAX(last_success_at) FROM event_health), "
            "(SELECT COUNT(*) FROM event_health WHERE disabled=1)"
        ).fetchone()
        return {"watches": r[0], "last_success_at": r[1], "disabled_events": r[2]}

    # --- health ---
    def health(self, event_hex_id: str) -> Health:
        row = self.conn.execute("SELECT * FROM event_health WHERE event_hex_id=?", (event_hex_id,)).fetchone()
        if not row:
            return Health(event_hex_id, None, 0, 0, False)
        return Health(event_hex_id, row["last_success_at"], row["consecutive_failures"],
                      row["blocked_count"], bool(row["disabled"]))

    def _save_health(self, h: Health) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO event_health(event_hex_id,last_success_at,consecutive_failures,blocked_count,disabled) "
                "VALUES(?,?,?,?,?) ON CONFLICT(event_hex_id) DO UPDATE SET "
                "last_success_at=excluded.last_success_at, consecutive_failures=excluded.consecutive_failures, "
                "blocked_count=excluded.blocked_count, disabled=excluded.disabled",
                (h.event_hex_id, h.last_success_at, h.consecutive_failures, h.blocked_count, int(h.disabled)),
            )

    def reenable_event(self, event_hex_id: str) -> bool:
        """重新登記活動時解除自動停用並清除限流計數；原本為停用時回傳 True。"""
        h = self.health(event_hex_id)
        if not (h.disabled or h.blocked_count or h.consecutive_failures):
            return False
        self._save_health(Health(event_hex_id, h.last_success_at, 0, 0, False))
        return h.disabled

    def mark_success(self, event_hex_id: str, now: float) -> None:
        h = self.health(event_hex_id)
        self._save_health(Health(event_hex_id, now, 0, 0, h.disabled))

    def mark_failure(self, event_hex_id: str, blocked: bool, max_blocked: int) -> Health:
        h = self.health(event_hex_id)
        blocked_count = h.blocked_count + 1 if blocked else 0
        new = Health(event_hex_id, h.last_success_at, h.consecutive_failures + 1, blocked_count,
                     h.disabled or (blocked and blocked_count >= max_blocked))
        self._save_health(new)
        return new
