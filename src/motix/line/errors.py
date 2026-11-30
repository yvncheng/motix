"""LINE 推播失敗型別與 HTTP 狀態分類。"""


class LineError(Exception):
    pass


class TransientError(LineError):
    """網路錯誤或 5xx，之後可重送。"""


class AuthError(LineError):
    """401/403：憑證無效或無權限。"""


class QuotaError(LineError):
    """429：額度用完或頻率限制。"""


class RejectedError(LineError):
    """其他 4xx：請求被拒絕。"""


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
