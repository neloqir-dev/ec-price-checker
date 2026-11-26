"""Yahoo!ショッピング 商品検索API(v3)から価格と在庫を取得する。

仕様: https://developer.yahoo.co.jp/webapi/shopping/v3/itemsearch.html
利用制限は 1秒に1回まで。呼び出し側(main.py)で間隔を空ける。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

from .config import Product
from .retry import call_with_retry

ENDPOINT = "https://shopping.yahooapis.jp/ShoppingWebService/V3/itemSearch"
USER_AGENT = "ec-price-checker/1.0"
RESULTS_PER_REQUEST = 20


class NoOfferError(LookupError):
    """検索結果に該当する商品が1件もなかった。"""


@dataclass(frozen=True)
class Offer:
    price: int
    in_stock: bool
    shop_name: str
    url: str


def build_params(product: Product, app_id: str) -> dict[str, str]:
    params = {
        "appid": app_id,
        "sort": "+price",
        "results": str(RESULTS_PER_REQUEST),
    }
    if product.jan_code:
        params["jan_code"] = product.jan_code
    if product.keyword:
        params["query"] = product.keyword
    if product.seller_id:
        params["seller_id"] = product.seller_id
    if product.condition in ("new", "used"):
        params["condition"] = product.condition
    if product.min_price is not None:
        params["price_from"] = str(product.min_price)
    return params


def pick_offer(hits: list[dict]) -> Offer:
    """記録する1件を選ぶ。在庫ありの最安値を優先し、全店で在庫切れなら最安値を記録する。"""
    candidates = [h for h in hits if isinstance(h.get("price"), int) and h["price"] > 0]
    if not candidates:
        raise NoOfferError("該当する商品が見つかりませんでした")
    in_stock = [h for h in candidates if h.get("inStock")]
    best = min(in_stock or candidates, key=lambda h: h["price"])
    seller = best.get("seller") or {}
    return Offer(
        price=best["price"],
        in_stock=bool(best.get("inStock")),
        shop_name=str(seller.get("name") or ""),
        url=str(best.get("url") or ""),
    )


def http_get_json(url: str, timeout: float = 20.0) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def fetch_offer(
    product: Product,
    app_id: str,
    *,
    get_json: Callable[[str], dict] = http_get_json,
    sleep: Callable[[float], None] | None = None,
) -> Offer:
    url = ENDPOINT + "?" + urllib.parse.urlencode(build_params(product, app_id))
    retry_options = {"sleep": sleep} if sleep else {}
    data = call_with_retry(lambda: get_json(url), **retry_options)
    return pick_offer(data.get("hits") or [])
