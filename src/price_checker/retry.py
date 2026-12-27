"""通信の失敗時に、間隔を広げながらやり直す。"""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
from typing import Callable, TypeVar

# 応答が途中で切れた・壊れていた、という失敗。もう一度問い合わせれば直ることがある
BROKEN_RESPONSE = (http.client.IncompleteRead, http.client.BadStatusLine, json.JSONDecodeError, UnicodeDecodeError)
BAD_URL = "URLの形が正しくありません。空白が入っていないか、https:// から始まっているか確かめてください"

T = TypeVar("T")
log = logging.getLogger(__name__)


def describe_error(error: Exception) -> str:
    """ログや通知に出す短い説明を作る。URL(=APIキーを含みうる)は出さない。"""
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    # 次の2つは、エラーの文に登録したURLがそのまま入るので、文を出さない
    if isinstance(error, http.client.InvalidURL) or "unknown url type" in str(error):
        return BAD_URL
    if isinstance(error, BROKEN_RESPONSE):
        return "応答が途中で切れたか、読み取れませんでした"
    if isinstance(error, urllib.error.URLError):
        return f"接続エラー({error.reason})"
    if isinstance(error, TimeoutError):
        return "タイムアウト"
    return f"{type(error).__name__}: {error}"


def is_retryable(error: Exception) -> bool:
    """やり直す価値のある失敗か。混雑(429)とサーバー側の不調(5xx)、通信断、途中で切れた応答のみ。"""
    if isinstance(error, urllib.error.HTTPError):
        return error.code == 429 or error.code >= 500
    return isinstance(error, (urllib.error.URLError, TimeoutError, ConnectionError, *BROKEN_RESPONSE))


def call_with_retry(
    func: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """func を最大 attempts 回まで実行する。待ち時間は 2秒 → 4秒 → … と倍にする。"""
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except Exception as error:  # noqa: BLE001 - 種類は is_retryable で判定する
            if attempt == attempts or not is_retryable(error):
                raise
            delay = base_delay * (2 ** (attempt - 1))
            log.warning(
                "取得に失敗(%s)。%s秒後にやり直します(%s/%s回目)",
                describe_error(error),
                delay,
                attempt,
                attempts,
            )
            sleep(delay)
    raise AssertionError("ここには到達しません")
