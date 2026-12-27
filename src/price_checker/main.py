"""毎朝の処理の入口:取得 → 履歴に保存 → 変動を通知。

使い方:
    python -m price_checker.main                   # Yahoo!ショッピングAPIから取得
    python -m price_checker.main --source sample --data-dir /tmp/trial --dry-run   # APIキーなしで試す
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import notify, sample_source, sheets, yahoo
from .config import Product, load_products
from .history import Change, Record, detect_changes, merge, previous_record, read_history, write_history
from .retry import describe_error

log = logging.getLogger("price_checker")

JST = ZoneInfo("Asia/Tokyo")
REQUEST_INTERVAL_SECONDS = 1.5  # Yahoo!の制限(1秒に1回)より長く空ける
RUN_LOG_FIELDS = ["実行日時", "取得元", "成功", "失敗", "変動", "メモ"]


def load_dotenv(path: Path) -> None:
    """手元で動かすとき用。.env の内容を環境変数に読み込む(設定済みの値は上書きしない)。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def read_meta(path: Path) -> dict:
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def write_meta(path: Path, meta: dict) -> None:
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def change_key(change: Change) -> str:
    """同じ日にもう一度動かしたとき、知らせ済みの変動かどうかを見分ける印。"""
    return f"{change.current.product_id}:{change.kind}:{change.current.price}"


def append_run_log(path: Path, row: dict[str, str]) -> None:
    is_new = not path.exists()
    with open(path, "a", encoding="utf-8-sig" if is_new else "utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=RUN_LOG_FIELDS, lineterminator="\n")
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def collect(
    products: list[Product],
    source: str,
    date: str,
    history: list[Record],
    *,
    app_id: str = "",
    sleep=None,
    fetch_offer=None,
    shops: dict[str, list[dict]] | None = None,
) -> tuple[list[Record], list[tuple[str, str]]]:
    """全商品を1件ずつ取得する。1商品の失敗で全体は止めず、失敗した商品は一覧にして返す。

    shops を渡すと、商品ごとの「店舗別の価格」をそこに入れる(画面の比較表に使う)。
    """
    sleep = sleep or time.sleep
    fetch_offer = fetch_offer or yahoo.fetch_offer
    records: list[Record] = []
    failures: list[tuple[str, str]] = []
    for index, product in enumerate(products):
        try:
            if source == "sample":
                offer = sample_source.next_offer(
                    product, date, previous_record(history, product.id, date)
                )
            else:
                if index > 0:
                    sleep(REQUEST_INTERVAL_SECONDS)
                offer = fetch_offer(product, app_id)
            records.append(
                Record(
                    date=date,
                    product_id=product.id,
                    product_name=product.name,
                    price=offer.price,
                    in_stock=offer.in_stock,
                    shop_name=offer.shop_name,
                    url=offer.url,
                )
            )
            if shops is not None:
                shops[product.id] = [
                    {"shop": o.shop_name, "price": o.price, "in_stock": o.in_stock, "url": o.url}
                    for o in (offer.others or (offer,))
                ]
            log.info("取得: %s %s円 在庫%s", product.name, offer.price, "あり" if offer.in_stock else "なし")
        except Exception as error:  # noqa: BLE001 - 失敗は記録して次の商品へ進む
            reason = str(error) if isinstance(error, yahoo.NoOfferError) else describe_error(error)
            log.error("取得失敗: %s(%s)", product.name, reason)
            failures.append((product.name, reason))
    return records, failures


def write_shops(path: Path, date: str, shops: dict[str, list[dict]]) -> None:
    """その日の「店舗別の価格」を保存する。取得できなかった商品は、前回の内容を残す。"""
    try:
        previous = json.loads(path.read_text(encoding="utf-8")).get("products", {})
    except (OSError, ValueError):
        previous = {}
    merged = {
        product_id: {"date": entry.get("date", ""), "shops": entry.get("shops", [])}
        for product_id, entry in previous.items()
        if isinstance(entry, dict)
    }
    for product_id, entries in shops.items():
        merged[product_id] = {"date": date, "shops": entries}
    path.write_text(json.dumps({"products": merged}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sheet_tabs(records: list[Record], watched: set[str]) -> list[dict]:
    """スプレッドシートに書き出す内容:見張っている商品の最新の状況と、これまでの履歴。

    履歴は受け口の上限(見出しを含めて20,000行)に収まるよう、新しい方から送る。
    """
    ordered = sorted(records, key=lambda r: (r.date, r.product_id))
    stock = lambda r: "あり" if r.in_stock else "なし"  # noqa: E731
    latest = []
    for product_id in dict.fromkeys(r.product_id for r in ordered):
        if product_id not in watched:
            continue  # 設定から外した商品。履歴には残すが、「最新」には出さない
        own = [r for r in ordered if r.product_id == product_id]
        last, before = own[-1], own[-2] if len(own) > 1 else None
        latest.append([
            last.product_name, last.price, last.price - before.price if before else "",
            stock(last), last.shop_name, last.date, last.url,
        ])
    recent = ordered[-(sheets.MAX_ROWS - 1):]
    if len(recent) < len(ordered):
        log.info("スプレッドシートの履歴は、新しい方から %s行だけ送ります(全期間はCSVにあります)", len(recent))
    return [
        sheets.tab("最新の価格", ["商品名", "価格", "前回比", "在庫", "店舗名", "記録日", "商品URL"], latest),
        sheets.tab(
            "価格の履歴",
            ["日付", "商品名", "価格", "在庫", "店舗名", "商品URL"],
            [[r.date, r.product_name, r.price, stock(r), r.shop_name, r.url] for r in recent],
        ),
    ]


def run(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    history_path = data_dir / "history.csv"
    meta_path = data_dir / "meta.json"
    now = datetime.now(JST)
    date = args.date or now.strftime("%Y-%m-%d")

    slack_url = os.environ.get("SLACK_WEBHOOK_URL", "")
    discord_url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    site_url = os.environ.get("SITE_URL", "")

    if args.source == "yahoo":
        app_id = os.environ.get("YAHOO_APP_ID", "")
        if not app_id:
            raise RuntimeError("YAHOO_APP_ID が設定されていません(.env または GitHub Secrets)")
        products = load_products(args.config)
    else:
        app_id = ""
        products = sample_source.products()

    history = read_history(history_path)
    before = read_meta(meta_path)
    # サンプルデータと実データを混ぜない。どちらの履歴かは、meta.json ではなく履歴の中身で見分ける
    # (meta.json が消えたり壊れたりしても、実データの履歴を捨てないため)
    has_sample = bool(history) and all(sample_source.is_sample(r) for r in history)
    if history and args.source == "sample" and not has_sample:
        raise RuntimeError(
            f"{data_dir} には実データの履歴があります。サンプルで試すときは --data-dir で別の場所を指定してください"
        )
    if has_sample and args.source != "sample":
        log.info("サンプルの履歴を消し、実データの記録を始めます")
        history = []
        (data_dir / "shops.json").unlink(missing_ok=True)

    shops: dict[str, list[dict]] = {}
    records, failures = collect(products, args.source, date, history, app_id=app_id, shops=shops)
    changes = detect_changes(history, records)
    write_shops(data_dir / "shops.json", date, shops)

    all_records = merge(history, records)
    write_history(history_path, all_records)
    notified = before.get("notified")
    already = notified.get("changes", []) if isinstance(notified, dict) and notified.get("date") == date else []
    meta = {
        "mode": args.source,
        "updated_at": now.isoformat(timespec="seconds"),
        "last_date": date,
        "ok": len(records),
        "failed": [{"name": name, "reason": reason} for name, reason in failures],
        "watched": [product.id for product in products],
        "notified": {"date": date, "changes": already},
    }
    write_meta(meta_path, meta)

    # 同じ日にもう一度動かしたときは、まだ知らせていない変動だけを知らせる
    fresh = [change for change in changes if change_key(change) not in already]
    message = notify.build_message(date, fresh, failures, site_url)
    notify_failed: list[str] = []
    if message and args.dry_run:
        log.info("通知の内容(--dry-run のため送信しません):\n%s", message)
    elif message:
        notify_failed = notify.send(message, slack_url=slack_url, discord_url=discord_url)
        if (slack_url or discord_url) and not notify_failed:
            meta["notified"]["changes"] = already + [change_key(change) for change in fresh]
            write_meta(meta_path, meta)

    # スプレッドシートへの書き出し(設定してある場合だけ)。確認のみの実行では送らない
    if not args.dry_run and sheets.push_if_configured(sheet_tabs(all_records, {p.id for p in products})):
        notify_failed.append("スプレッドシート")

    append_run_log(
        data_dir / "run_log.csv",
        {
            "実行日時": now.strftime("%Y-%m-%d %H:%M"),
            "取得元": args.source,
            "成功": str(len(records)),
            "失敗": str(len(failures)),
            "変動": str(len(changes)),
            "メモ": "送信失敗: " + "・".join(notify_failed) if notify_failed else "",
        },
    )
    log.info("完了: 成功 %s件 / 失敗 %s件 / 変動 %s件", len(records), len(failures), len(changes))
    return 1 if failures or notify_failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="競合価格チェッカー")
    parser.add_argument("--source", choices=["yahoo", "sample"], default="yahoo")
    parser.add_argument("--config", default="config/products.toml")
    parser.add_argument("--data-dir", default="docs/data")
    parser.add_argument("--date", help="記録する日付(YYYY-MM-DD)。省略時は今日(日本時間)")
    parser.add_argument("--dry-run", action="store_true", help="通知を送らず内容だけ表示する")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv(Path(".env"))

    try:
        return run(args)
    except Exception as error:  # noqa: BLE001 - 想定外の失敗も通知してから終了する
        log.exception("処理が途中で止まりました")
        if not args.dry_run:
            notify.send(
                f"【競合価格チェッカー】処理が途中で止まりました\n{describe_error(error)}",
                slack_url=os.environ.get("SLACK_WEBHOOK_URL", ""),
                discord_url=os.environ.get("DISCORD_WEBHOOK_URL", ""),
            )
        return 1


if __name__ == "__main__":
    sys.exit(main())
