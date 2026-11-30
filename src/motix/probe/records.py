"""探測結果的 JSON Lines 格式：start / request / end。不記錄回應本文。"""
import json
from typing import IO

END_REASONS = ("completed", "aborted_blocked", "interrupted", "setup_failed")


class RecordWriter:
    def __init__(self, fp: IO[str]):
        self._fp = fp

    def write(self, record: dict) -> None:
        self._fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fp.flush()


def read_records(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
