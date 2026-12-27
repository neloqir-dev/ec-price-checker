"""APIキーなしで動かすための、架空のサンプルデータ。

商品名・店舗名・価格はすべて作りもので、実在の商品や店舗とは関係ありません。
同じ日付なら何度動かしても同じ値になります。
"""

from __future__ import annotations

import random

from .config import Product
from .history import Record
from .yahoo import Offer

# (商品, 基準価格)
CATALOG: list[tuple[Product, int]] = [
    (Product(id="coffee-beans-1kg", name="【サンプル】コーヒー豆 ブレンド 1kg", keyword="sample"), 2480),
    (Product(id="protein-vanilla-1kg", name="【サンプル】プロテイン バニラ味 1kg", keyword="sample"), 3980),
    (Product(id="wireless-earphones", name="【サンプル】ワイヤレスイヤホン", keyword="sample"), 6980),
    (Product(id="mobile-battery-10000", name="【サンプル】モバイルバッテリー 10000mAh", keyword="sample"), 2980),
    (Product(id="laundry-detergent-refill", name="【サンプル】洗濯洗剤 詰め替え 大容量", keyword="sample"), 1280),
    (Product(id="dog-food-3kg", name="【サンプル】ドッグフード チキン 3kg", keyword="sample"), 4580),
]
SHOPS = ["サンプル商店A", "サンプル商店B", "サンプル商店C", "サンプル商店D"]

PRICE_CHANGE_RATE = 0.14  # 1日に価格が動く確率
STOCK_OUT_RATE = 0.03  # 在庫ありの日に在庫切れになる確率
RESTOCK_RATE = 0.45  # 在庫切れの日に入荷する確率


def products() -> list[Product]:
    return [product for product, _ in CATALOG]


def is_sample(record: Record) -> bool:
    """この作品が作ったサンプルの行か。"""
    return record.product_name.startswith("【サンプル】") and any(p.id == record.product_id for p, _ in CATALOG)


def _base_price(product_id: str) -> int:
    for product, base in CATALOG:
        if product.id == product_id:
            return base
    raise KeyError(product_id)


def next_offer(product: Product, date: str, previous: Record | None) -> Offer:
    """前日の記録から、その日の価格と在庫を作る。"""
    rng = random.Random(f"{product.id}:{date}")
    base = _base_price(product.id)
    if previous is None:
        return _with_other_shops(Offer(price=base, in_stock=True, shop_name=rng.choice(SHOPS), url=""), rng)

    price = previous.price
    shop = previous.shop_name or SHOPS[0]
    if previous.in_stock:
        in_stock = rng.random() >= STOCK_OUT_RATE
    else:
        in_stock = rng.random() < RESTOCK_RATE

    if in_stock and rng.random() < PRICE_CHANGE_RATE:
        step = rng.choice([-0.06, -0.04, -0.03, -0.02, 0.02, 0.03, 0.04])
        candidate = round(price * (1 + step) / 10) * 10
        # 基準価格から離れすぎないようにする
        lowest = round(base * 0.8 / 10) * 10
        highest = round(base * 1.15 / 10) * 10
        price = min(max(candidate, lowest), highest)
        shop = rng.choice(SHOPS)
    return _with_other_shops(Offer(price=price, in_stock=in_stock, shop_name=shop, url=""), rng)


def _with_other_shops(best: Offer, rng: random.Random) -> Offer:
    """最安の店のほかに、少し高い値段の店を足す。全店で在庫切れの日は、どの店も在庫切れにする。"""
    others = [best]
    for shop in SHOPS:
        if shop == best.shop_name:
            continue
        price = round(best.price * (1 + rng.choice([0.01, 0.02, 0.03, 0.05, 0.08])) / 10) * 10
        in_stock = best.in_stock and rng.random() > 0.2
        others.append(Offer(price=max(price, best.price + 10), in_stock=in_stock, shop_name=shop, url=""))
    others.sort(key=lambda o: (not o.in_stock, o.price))
    return Offer(best.price, best.in_stock, best.shop_name, best.url, others=tuple(others))
