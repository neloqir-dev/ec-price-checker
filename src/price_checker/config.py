"""監視する商品の設定ファイル(TOML)を読み込む。"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    """設定ファイルの書き方に誤りがあるときのエラー。"""


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    keyword: str = ""
    jan_code: str = ""
    seller_id: str = ""
    condition: str = "new"
    min_price: int | None = None


_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def load_products(path: str | Path) -> list[Product]:
    with open(path, "rb") as f:
        data = tomllib.load(f)
    return parse_products(data)


def parse_products(data: dict) -> list[Product]:
    entries = data.get("products") or []
    if not entries:
        raise ConfigError("監視する商品が1件も書かれていません([[products]] を追加してください)")

    products: list[Product] = []
    seen: set[str] = set()
    for number, entry in enumerate(entries, start=1):
        where = f"{number}件目の商品"
        product_id = str(entry.get("id", "")).strip()
        name = str(entry.get("name", "")).strip()
        keyword = str(entry.get("keyword", "")).strip()
        jan_code = str(entry.get("jan_code", "")).strip()
        condition = str(entry.get("condition", "new")).strip()
        min_price = entry.get("min_price")

        if not _ID_PATTERN.match(product_id):
            raise ConfigError(f"{where}: id は半角の英小文字・数字・ハイフンで書いてください")
        if product_id in seen:
            raise ConfigError(f"{where}: id「{product_id}」が重複しています")
        if not name:
            raise ConfigError(f"{where}: name(画面に出す商品名)を書いてください")
        if not keyword and not jan_code:
            raise ConfigError(f"{where}: keyword か jan_code のどちらかを書いてください")
        if jan_code and not (jan_code.isascii() and jan_code.isdigit()):
            raise ConfigError(f"{where}: jan_code は半角の数字だけで書いてください")
        if condition not in ("new", "used", "any"):
            raise ConfigError(f"{where}: condition は new / used / any のいずれかです")
        if min_price is not None and (not isinstance(min_price, int) or min_price < 0):
            raise ConfigError(f"{where}: min_price は0以上の整数で書いてください")

        seen.add(product_id)
        products.append(
            Product(
                id=product_id,
                name=name,
                keyword=keyword,
                jan_code=jan_code,
                seller_id=str(entry.get("seller_id", "")).strip(),
                condition=condition,
                min_price=min_price,
            )
        )
    return products
