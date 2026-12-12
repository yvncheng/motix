"""LINE 推播失敗型別與 HTTP 狀態分類。"""
from motix.detection.notifier import DeliveryUnavailable


class LineError(Exception):
    pass


class TransientError(LineError):
    """網路錯誤或 5xx，之後可重送。"""


class AuthError(LineError, DeliveryUnavailable):
    """401/403：憑證無效或無權限。"""


class QuotaError(LineError, DeliveryUnavailable):
    """429：額度用完或頻率限制。"""


class RejectedError(LineError, DeliveryUnavailable):
    """其他 4xx：請求被拒絕（多半是 user ID 等設定錯誤，每則都會失敗）。"""


def classify_status(status: int) -> type[LineError] | None:
    if 200 <= status < 300:
        return None
    if status in (401, 403):
        return AuthError
    if status == 429:
        return QuotaError
    if 400 <= status < 500:
        return RejectedError
    return TransientError
