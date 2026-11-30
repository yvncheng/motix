"""LINE push 客戶端、憑證讀取與 Notifier。"""
import logging
import os
import ssl
from dataclasses import dataclass

import httpx
import truststore

from motix.detection.store import ReleaseEvent
from motix.line.errors import LineError, TransientError, classify_status
from motix.line.messages import change_retry_key, format_notification

PUSH_URL = "https://api.line.me/v2/bot/message/push"
ENV_TOKEN = "MOTIX_LINE_TOKEN"
ENV_USER = "MOTIX_LINE_USER_ID"
ENV_ADMIN = "MOTIX_LINE_ADMIN_ID"

log = logging.getLogger("motix.line")


class CredentialsError(ValueError):
    pass


@dataclass(frozen=True)
class Credentials:
    token: str
    user_id: str
    admin_id: str

    def __repr__(self) -> str:
        return "Credentials(<hidden>)"


def mask(user_id: str) -> str:
    return user_id[:4] + "…"


def load_credentials(env=None) -> Credentials:
    env = os.environ if env is None else env
    missing = [n for n in (ENV_TOKEN, ENV_USER) if not env.get(n)]
    if missing:
        raise CredentialsError(f"缺少環境變數: {', '.join(missing)}")
    user = env[ENV_USER]
    return Credentials(env[ENV_TOKEN], user, env.get(ENV_ADMIN) or user)


def make_line_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
        timeout=15.0,
        transport=transport,
    )


class LineClient:
    def __init__(self, token: str, client: httpx.Client | None = None):
        self._token = token
        self._client = client or make_line_client()

    def push(self, to: str, text: str, retry_key: str) -> None:
        try:
            resp = self._client.post(
                PUSH_URL,
                headers={"Authorization": f"Bearer {self._token}", "X-Line-Retry-Key": retry_key},
                json={"to": to, "messages": [{"type": "text", "text": text}]},
            )
        except httpx.HTTPError as e:
            # 例外訊息可能含請求細節，只保留型別名稱
            raise TransientError(f"網路錯誤: {type(e).__name__}") from None
        cls = classify_status(resp.status_code)
        if cls is None:
            return
        raise cls(f"HTTP {resp.status_code}: {_line_message(resp)}")


def _line_message(resp: httpx.Response) -> str:
    try:
        return str(resp.json().get("message", ""))[:200]
    except Exception:
        return ""


class LineNotifier:
    def __init__(self, client: LineClient, creds: Credentials):
        self.client = client
        self.creds = creds

    def notify(self, event: ReleaseEvent) -> None:
        try:
            self.client.push(self.creds.user_id, format_notification(event), change_retry_key(event.change_id))
        except LineError as e:
            log.error("LINE 推播失敗 (%s): %s", type(e).__name__, e)
            raise
