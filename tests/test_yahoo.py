import http.client
import json
import urllib.error
import urllib.parse

import pytest

from price_checker.config import Product
from price_checker.notify import http_post_json
from price_checker.retry import call_with_retry, describe_error
from price_checker.yahoo import NoOfferError, build_params, fetch_offer, pick_offer


def hit(price, in_stock=True, shop="店舗"):
    return {
        "price": price,
        "inStock": in_stock,
        "url": f"https://store.shopping.yahoo.co.jp/example/{price}.html",
        "seller": {"name": shop},
    }


def http_error(code):
    return urllib.error.HTTPError("https://example.invalid/?appid=SECRET", code, "error", None, None)


def test_build_params_for_jan_code():
    params = build_params(Product(id="a", name="A", jan_code="4900000000000"), "APPID")
    assert params["jan_code"] == "4900000000000"
    assert params["sort"] == "+price"
    assert params["condition"] == "new"
    assert "query" not in params


def test_build_params_with_options():
    product = Product(id="a", name="A", keyword="コーヒー", seller_id="shop", condition="any", min_price=500)
    params = build_params(product, "APPID")
    assert params["query"] == "コーヒー"
    assert params["seller_id"] == "shop"
    assert params["price_from"] == "500"
    assert "condition" not in params


def test_pick_offer_prefers_cheapest_in_stock():
    offer = pick_offer([hit(900, in_stock=False), hit(1200, shop="B店"), hit(1000, shop="A店")])
    assert (offer.price, offer.in_stock, offer.shop_name) == (1000, True, "A店")


def test_pick_offer_reports_out_of_stock_when_nothing_is_available():
    offer = pick_offer([hit(1500, in_stock=False), hit(1300, in_stock=False)])
    assert (offer.price, offer.in_stock) == (1300, False)


def test_pick_offer_without_hits_raises():
    with pytest.raises(NoOfferError):
        pick_offer([])


def test_fetch_offer_encodes_plus_sign_and_parses_response():
    seen = []

    def get_json(url):
        seen.append(url)
        return {"hits": [hit(980)]}

    offer = fetch_offer(Product(id="a", name="A", keyword="お茶 2L"), "APPID", get_json=get_json)
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(seen[0]).query)
    assert "sort=%2Bprice" in seen[0]
    assert query["query"] == ["お茶 2L"]
    assert offer.price == 980


def test_fetch_offer_retries_on_rate_limit_then_succeeds():
    calls = []
    waits = []

    def get_json(url):
        calls.append(url)
        if len(calls) < 3:
            raise http_error(429)
        return {"hits": [hit(500)]}

    offer = fetch_offer(Product(id="a", name="A", keyword="x"), "APPID", get_json=get_json, sleep=waits.append)
    assert offer.price == 500
    assert len(calls) == 3
    assert waits == [2.0, 4.0]


def test_retry_gives_up_after_three_attempts():
    calls = []

    def always_fail():
        calls.append(1)
        raise http_error(503)

    with pytest.raises(urllib.error.HTTPError):
        call_with_retry(always_fail, sleep=lambda _: None)
    assert len(calls) == 3


def test_retry_does_not_repeat_client_errors():
    calls = []

    def forbidden():
        calls.append(1)
        raise http_error(403)

    with pytest.raises(urllib.error.HTTPError):
        call_with_retry(forbidden, sleep=lambda _: None)
    assert len(calls) == 1


def test_error_description_never_contains_the_url():
    assert describe_error(http_error(403)) == "HTTP 403"
    assert "SECRET" not in describe_error(urllib.error.URLError("timed out"))


def test_other_shops_keep_one_offer_per_shop_with_in_stock_first():
    from price_checker.yahoo import shop_offers

    hits = [
        {"price": 900, "inStock": False, "seller": {"name": "A店"}, "url": "https://a.example/1"},
        {"price": 1000, "inStock": True, "seller": {"name": "B店"}, "url": "https://b.example/1"},
        {"price": 1100, "inStock": True, "seller": {"name": "B店"}, "url": "https://b.example/2"},
        {"price": 1200, "inStock": True, "seller": {"name": "C店"}, "url": "https://c.example/1"},
    ]
    offers = shop_offers(hits)
    assert [(o.shop_name, o.price, o.in_stock) for o in offers] == [
        ("B店", 1000, True), ("C店", 1200, True), ("A店", 900, False),
    ]
    assert pick_offer(hits).others == offers
    assert pick_offer(hits).shop_name == "B店"  # 記録する1件は、在庫ありの最安


def test_looks_beyond_the_first_page_when_every_hit_is_out_of_stock():
    seen, waits = [], []

    def get_json(url):
        seen.append(url)
        if "in_stock=true" in url:
            return {"hits": [hit(1500, shop="在庫のある店")]}
        return {"hits": [hit(1000 + i, in_stock=False, shop=f"店{i}") for i in range(20)]}

    offer = fetch_offer(Product(id="a", name="A", keyword="x"), "APPID", get_json=get_json, sleep=waits.append)
    assert (offer.price, offer.in_stock, offer.shop_name) == (1500, True, "在庫のある店")
    assert offer.others[0].shop_name == "在庫のある店"
    assert len(seen) == 2 and waits == [1.5]  # 2回目の前にも間隔を空ける


def test_asks_only_once_when_all_results_fit_or_something_is_in_stock():
    for hits in ([hit(1000, in_stock=False)] * 19, [hit(1000, in_stock=False)] * 19 + [hit(1100)]):
        seen = []

        def get_json(url):
            seen.append(url)
            return {"hits": hits}

        fetch_offer(Product(id="a", name="A", keyword="x"), "APPID", get_json=get_json, sleep=lambda _: None)
        assert len(seen) == 1


@pytest.mark.parametrize(
    "error", [http.client.IncompleteRead(b"{"), json.JSONDecodeError("bad", "{", 1), http.client.BadStatusLine("x")]
)
def test_retry_when_the_response_was_cut_off(error):
    calls = []

    def cut_once():
        calls.append(1)
        if len(calls) == 1:
            raise error
        return "ok"

    assert call_with_retry(cut_once, sleep=lambda _: None) == "ok"


@pytest.mark.parametrize("url", ["https://127.0.0.1:9/services/SECRET PART", "127.0.0.1/services/SECRET"])
def test_a_mistyped_webhook_url_is_not_written_to_the_log(url):
    with pytest.raises(Exception) as caught:
        http_post_json(url, {})  # 形が正しくないので、通信の前に止まる
    assert "SECRET" not in describe_error(caught.value)
    assert "URLの形" in describe_error(caught.value)
