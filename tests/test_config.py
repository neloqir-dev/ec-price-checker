import pytest

from price_checker.config import ConfigError, load_products, parse_products


def test_repository_config_is_valid():
    products = load_products("config/products.toml")
    assert len(products) >= 1


def test_parse_minimal_product():
    products = parse_products({"products": [{"id": "a-1", "name": "商品A", "jan_code": "4900000000000"}]})
    assert products[0].id == "a-1"
    assert products[0].condition == "new"


@pytest.mark.parametrize(
    "entry, expected",
    [
        ({"id": "A B", "name": "x", "keyword": "x"}, "id は"),
        ({"id": "a", "name": "", "keyword": "x"}, "name"),
        ({"id": "a", "name": "x"}, "keyword か jan_code"),
        ({"id": "a", "name": "x", "jan_code": "49-00"}, "数字だけ"),
        ({"id": "a", "name": "x", "jan_code": "４９００００００００００００"}, "半角の数字だけ"),
        ({"id": "a", "name": "x", "keyword": "x", "condition": "old"}, "condition"),
        ({"id": "a", "name": "x", "keyword": "x", "min_price": -1}, "min_price"),
    ],
)
def test_invalid_entries_are_rejected(entry, expected):
    with pytest.raises(ConfigError, match=expected):
        parse_products({"products": [entry]})


def test_duplicate_ids_are_rejected():
    entry = {"id": "a", "name": "x", "keyword": "x"}
    with pytest.raises(ConfigError, match="重複"):
        parse_products({"products": [entry, entry]})


def test_empty_config_is_rejected():
    with pytest.raises(ConfigError, match="1件も"):
        parse_products({})
