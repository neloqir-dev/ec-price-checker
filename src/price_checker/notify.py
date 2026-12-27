"""SlackとDiscordへの通知(どちらもWebhook)。"""

from __future__ import annotations

import json
import logging
import urllib.request
from typing import Callable

from .history import Change
from .retry import call_with_retry, describe_error

log = logging.getLogger(__name__)

DISCORD_LIMIT = 1900  # Discordは1通2,000文字まで
USER_AGENT = "ec-price-checker/1.0"

STILL_OUT_OF_STOCK = " ※在庫切れのまま"

_LABELS = {
    "price_down": "▼ 値下げ",
    "price_up": "▲ 値上げ",
    "out_of_stock": "✕ 在庫切れ",
    "restocked": "○ 入荷",
}
_ORDER = ["price_down", "price_up", "out_of_stock", "restocked"]


def yen(value: int) -> str:
    return f"{value:,}円"


def format_change(change: Change) -> str:
    label = _LABELS[change.kind]
    name = change.current.product_name
    shop = f"/{change.current.shop_name}" if change.current.shop_name else ""
    if change.kind in ("price_down", "price_up"):
        diff = change.price_diff
        sign = "+" if diff > 0 else "-"
        return (
            f"{label} {name}:{yen(change.previous.price)} → {yen(change.current.price)}"
            f"({sign}{yen(abs(diff))}){shop}{'' if change.current.in_stock else STILL_OUT_OF_STOCK}"
        )
    if change.kind == "restocked" and change.price_diff != 0:
        return f"{label} {name}:{yen(change.current.price)}(前回 {yen(change.previous.price)}){shop}"
    return f"{label} {name}:{yen(change.current.price)}{shop}"


def build_message(
    date: str,
    changes: list[Change],
    failures: list[tuple[str, str]],
    site_url: str = "",
) -> str | None:
    """通知文を作る。変動も失敗もなければ None(通知しない)。"""
    if not changes and not failures:
        return None

    lines = [f"【競合価格チェッカー】{date} 変動 {len(changes)}件"]
    for kind in _ORDER:
        lines.extend(format_change(c) for c in changes if c.kind == kind)
    if failures:
        lines.append(f"⚠ 取得できなかった商品 {len(failures)}件")
        lines.extend(f"・{name}({reason})" for name, reason in failures)
    if site_url:
        lines.append(f"一覧画面: {site_url}")
    return "\n".join(lines)


def http_post_json(url: str, payload: dict, timeout: float = 15.0) -> None:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout):
        pass


def escape_slack(text: str) -> str:
    """Slackの決まりで < > & を置きかえる。店舗名などに <!channel> があっても、全員への呼び出しにならない。"""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def send(
    text: str,
    *,
    slack_url: str = "",
    discord_url: str = "",
    post_json: Callable[[str, dict], None] = http_post_json,
    sleep: Callable[[float], None] | None = None,
) -> list[str]:
    """登録されている宛先すべてに送る。送れなかった宛先の名前を返す。"""
    targets = []
    if slack_url:
        targets.append(("Slack", slack_url, {"text": escape_slack(text)}))
    if discord_url:
        content = text if len(text) <= DISCORD_LIMIT else text[:DISCORD_LIMIT] + "\n…(以下省略)"
        # allowed_mentions を空にすると、本文に @everyone があっても呼び出しにならない
        targets.append(("Discord", discord_url, {"content": content, "allowed_mentions": {"parse": []}}))
    if not targets:
        log.info("通知先が未登録のため、通知は送りません")
        return []

    retry_options = {"sleep": sleep} if sleep else {}
    failed: list[str] = []
    for name, url, payload in targets:
        try:
            call_with_retry(lambda: post_json(url, payload), **retry_options)
            log.info("%s に通知しました", name)
        except Exception as error:  # noqa: BLE001 - 通知の失敗で全体を止めない
            log.error("%s への通知に失敗しました(%s)", name, describe_error(error))
            failed.append(name)
    return failed
