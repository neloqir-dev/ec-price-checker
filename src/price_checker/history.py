"""価格履歴(CSV)の読み書きと、前回からの変動の判定。"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

# Excelでそのまま開けるよう、見出しは日本語・文字コードはBOM付きUTF-8にする
FIELDS = ["日付", "商品ID", "商品名", "価格", "在庫", "店舗名", "商品URL"]
IN_STOCK = "あり"
OUT_OF_STOCK = "なし"

# 表計算ソフトで開いたときに「式」として動く書き出し。数として正しい値(-200 など)は除く
_FORMULA_START = re.compile(r"[=+\-@\t\r\n]")
_NUMBER = re.compile(r"[+-]?\d+(\.\d+)?", re.ASCII)


def escape_cell(text: str) -> str:
    """式として動く文字の先頭に ' を付ける。"""
    return "'" + text if _FORMULA_START.match(text) and not _NUMBER.fullmatch(text) else text


def unescape_cell(text: str) -> str:
    """escape_cell で付けた ' を外す(画面や通知には、元の文字を出す)。"""
    return text[1:] if text[:1] == "'" and _FORMULA_START.match(text[1:]) else text


@dataclass(frozen=True)
class Record:
    date: str  # YYYY-MM-DD
    product_id: str
    product_name: str
    price: int
    in_stock: bool
    shop_name: str = ""
    url: str = ""

    def to_row(self) -> dict[str, str]:
        return {
            "日付": self.date,
            "商品ID": self.product_id,
            "商品名": escape_cell(self.product_name),
            "価格": str(self.price),
            "在庫": IN_STOCK if self.in_stock else OUT_OF_STOCK,
            "店舗名": escape_cell(self.shop_name),
            "商品URL": escape_cell(self.url),
        }

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "Record":
        return cls(
            date=row["日付"],
            product_id=row["商品ID"],
            product_name=unescape_cell(row["商品名"]),
            price=int(row["価格"]),
            in_stock=row["在庫"] == IN_STOCK,
            shop_name=unescape_cell(row.get("店舗名", "")),
            url=unescape_cell(row.get("商品URL", "")),
        )


@dataclass(frozen=True)
class Change:
    kind: str  # price_down / price_up / out_of_stock / restocked
    previous: Record
    current: Record

    @property
    def price_diff(self) -> int:
        return self.current.price - self.previous.price


def read_history(path: str | Path) -> list[Record]:
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [Record.from_row(row) for row in csv.DictReader(f)]


def write_history(path: str | Path, records: list[Record]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(records, key=lambda r: (r.date, r.product_id))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(r.to_row() for r in ordered)


def merge(history: list[Record], new_records: list[Record]) -> list[Record]:
    """同じ日・同じ商品の行は新しい方で置きかえる(同じ日に2回動かしても行が増えない)。"""
    replaced = {(r.date, r.product_id) for r in new_records}
    kept = [r for r in history if (r.date, r.product_id) not in replaced]
    return kept + new_records


def previous_record(history: list[Record], product_id: str, before_date: str) -> Record | None:
    earlier = [r for r in history if r.product_id == product_id and r.date < before_date]
    return max(earlier, key=lambda r: r.date) if earlier else None


def detect_changes(history: list[Record], new_records: list[Record]) -> list[Change]:
    """前回の記録と比べて、価格か在庫が変わった商品を返す。初めて記録した商品は含めない。"""
    changes: list[Change] = []
    for current in new_records:
        previous = previous_record(history, current.product_id, current.date)
        if previous is None:
            continue
        if previous.in_stock and not current.in_stock:
            changes.append(Change("out_of_stock", previous, current))
        elif not previous.in_stock and current.in_stock:
            changes.append(Change("restocked", previous, current))
        elif current.price < previous.price:
            changes.append(Change("price_down", previous, current))
        elif current.price > previous.price:
            changes.append(Change("price_up", previous, current))
    return changes
