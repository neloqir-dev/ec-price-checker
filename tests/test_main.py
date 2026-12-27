import json
import urllib.error

from price_checker import main as app
from price_checker.config import Product
from price_checker.history import Record, read_history
from price_checker.yahoo import NoOfferError, Offer


def test_sample_run_writes_history_meta_and_log(tmp_path):
    code = app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-01", "--dry-run"])
    assert code == 0
    assert len(read_history(tmp_path / "history.csv")) == 6
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["mode"] == "sample"
    assert meta["failed"] == []
    assert (tmp_path / "run_log.csv").exists()


def test_running_twice_on_the_same_day_does_not_duplicate_rows(tmp_path):
    args = ["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-01", "--dry-run"]
    app.main(args)
    first = (tmp_path / "history.csv").read_text(encoding="utf-8-sig")
    app.main(args)
    assert (tmp_path / "history.csv").read_text(encoding="utf-8-sig") == first
    assert len((tmp_path / "run_log.csv").read_text(encoding="utf-8-sig").splitlines()) == 3


def test_history_grows_day_by_day(tmp_path):
    for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
        app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", day, "--dry-run"])
    assert len(read_history(tmp_path / "history.csv")) == 18


def test_switching_source_discards_sample_history(tmp_path, monkeypatch):
    app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-01", "--dry-run"])
    monkeypatch.setenv("YAHOO_APP_ID", "APPID")
    monkeypatch.setattr(app.yahoo, "fetch_offer", lambda product, app_id: Offer(1000, True, "店舗", ""))
    monkeypatch.setattr(app.time, "sleep", lambda _: None)

    code = app.main(["--source", "yahoo", "--data-dir", str(tmp_path), "--date", "2026-01-02", "--dry-run"])

    assert code == 0
    history = read_history(tmp_path / "history.csv")
    assert {r.date for r in history} == {"2026-01-02"}
    assert not any("サンプル" in r.product_name for r in history)


def test_collect_waits_between_requests_and_keeps_going_after_a_failure():
    products = [Product(id=f"p{i}", name=f"商品{i}", keyword="x") for i in range(3)]
    waits = []

    def fetch_offer(product, app_id):
        if product.id == "p0":
            raise urllib.error.HTTPError("https://example.invalid", 500, "error", None, None)
        if product.id == "p1":
            raise NoOfferError("該当する商品が見つかりませんでした")
        return Offer(1200, True, "店舗", "https://example.com/item")

    records, failures = app.collect(
        products, "yahoo", "2026-01-01", [], app_id="APPID", sleep=waits.append, fetch_offer=fetch_offer
    )

    assert [r.product_id for r in records] == ["p2"]
    assert failures == [("商品0", "HTTP 500"), ("商品1", "該当する商品が見つかりませんでした")]
    assert waits == [app.REQUEST_INTERVAL_SECONDS] * 2


def test_missing_app_id_fails_without_touching_data(tmp_path, monkeypatch):
    monkeypatch.delenv("YAHOO_APP_ID", raising=False)
    monkeypatch.chdir(tmp_path)  # .env を読み込ませない
    code = app.main(["--source", "yahoo", "--data-dir", str(tmp_path / "data"), "--dry-run"])
    assert code == 1
    assert not (tmp_path / "data" / "history.csv").exists()


def capture_sheet(monkeypatch, response=None, error=None):
    """スプレッドシートへの送信を横取りして、送られた内容を集める。"""
    sent = []

    def post_json(url, payload):
        sent.append((url, payload))
        if error:
            raise error
        return response or {"ok": True}

    monkeypatch.setenv("SHEETS_WEBHOOK_URL", "https://script.example/exec")
    monkeypatch.setenv("SHEETS_TOKEN", "TOKEN")
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    monkeypatch.setattr(app.sheets, "http_post_json", post_json)
    monkeypatch.setattr("price_checker.retry.time.sleep", lambda _: None)
    return sent


def test_history_is_pushed_to_the_spreadsheet_when_configured(tmp_path, monkeypatch):
    sent = capture_sheet(monkeypatch)
    for day in ("2026-01-01", "2026-01-02"):
        assert app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", day]) == 0

    url, payload = sent[-1]
    assert (url, payload["token"]) == ("https://script.example/exec", "TOKEN")
    latest, history = payload["tabs"]
    assert latest["name"] == "最新の価格"
    assert latest["rows"][0] == ["商品名", "価格", "前回比", "在庫", "店舗名", "記録日", "商品URL"]
    assert len(latest["rows"]) == 1 + 6
    assert all(isinstance(row[1], int) and row[5] == "2026-01-02" for row in latest["rows"][1:])  # 価格は数のまま送る
    assert history["name"] == "価格の履歴"
    assert len(history["rows"]) == 1 + 12  # 毎回、全期間をまとめて送る(重複しない)


def test_spreadsheet_is_not_touched_without_settings_or_on_dry_run(tmp_path, monkeypatch):
    sent = capture_sheet(monkeypatch)
    app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-01", "--dry-run"])
    assert sent == []
    monkeypatch.delenv("SHEETS_WEBHOOK_URL")
    app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-02"])
    assert sent == []


def test_spreadsheet_failure_is_logged_but_history_is_still_saved(tmp_path, monkeypatch):
    capture_sheet(monkeypatch, response={"ok": False, "error": "unauthorized"})
    assert app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-01"]) == 1
    assert len(read_history(tmp_path / "history.csv")) == 6
    assert "送信失敗: スプレッドシート" in (tmp_path / "run_log.csv").read_text(encoding="utf-8-sig")


def test_shop_prices_are_saved_and_match_the_recorded_price(tmp_path):
    import json

    from price_checker.history import read_history

    assert app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-01", "--dry-run"]) == 0
    assert app.main(["--source", "sample", "--data-dir", str(tmp_path), "--date", "2026-01-02", "--dry-run"]) == 0
    shops = json.loads((tmp_path / "shops.json").read_text(encoding="utf-8"))["products"]
    latest = {r.product_id: r for r in read_history(tmp_path / "history.csv") if r.date == "2026-01-02"}
    assert set(shops) == set(latest)
    for product_id, entry in shops.items():
        assert entry["date"] == "2026-01-02"
        assert len(entry["shops"]) >= 2
        best = entry["shops"][0]
        assert (best["price"], best["shop"]) == (latest[product_id].price, latest[product_id].shop_name)
        assert all(shop["price"] >= best["price"] for shop in entry["shops"] if shop["in_stock"] == best["in_stock"])


def test_shop_prices_of_a_failed_product_keep_the_previous_ones(tmp_path):
    import json

    app.write_shops(tmp_path / "shops.json", "2026-01-01", {"a": [{"shop": "A店", "price": 100, "in_stock": True, "url": ""}]})
    app.write_shops(tmp_path / "shops.json", "2026-01-02", {"b": [{"shop": "B店", "price": 200, "in_stock": True, "url": ""}]})
    products = json.loads((tmp_path / "shops.json").read_text(encoding="utf-8"))["products"]
    assert products["a"]["date"] == "2026-01-01" and products["b"]["date"] == "2026-01-02"


def use_yahoo(tmp_path, monkeypatch, ids=("a",)):
    """本物のYahoo!の代わりに、決めた値段を返す。返り値の辞書で値段を変えられる。"""
    price = {"value": 1000}
    config = tmp_path / "products.toml"
    config.write_text("".join(f'[[products]]\nid = "{i}"\nname = "商品{i}"\nkeyword = "x"\n' for i in ids), encoding="utf-8")
    monkeypatch.setenv("YAHOO_APP_ID", "APPID")
    for name in ("SLACK_WEBHOOK_URL", "DISCORD_WEBHOOK_URL", "SHEETS_WEBHOOK_URL", "SITE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(app.yahoo, "fetch_offer", lambda product, app_id: Offer(price["value"], True, "店舗", ""))
    monkeypatch.setattr(app.time, "sleep", lambda _: None)
    return price


def run_yahoo(tmp_path, date, *extra):
    return app.main(
        ["--config", str(tmp_path / "products.toml"), "--data-dir", str(tmp_path / "data"), "--date", date, *extra]
    )


def test_history_survives_a_missing_or_broken_meta_file(tmp_path, monkeypatch):
    use_yahoo(tmp_path, monkeypatch)
    meta = tmp_path / "data" / "meta.json"
    run_yahoo(tmp_path, "2026-01-01")
    meta.unlink()
    assert run_yahoo(tmp_path, "2026-01-02") == 0
    meta.write_text("{こわれた", encoding="utf-8")
    assert run_yahoo(tmp_path, "2026-01-03") == 0
    assert [r.date for r in read_history(tmp_path / "data" / "history.csv")] == ["2026-01-01", "2026-01-02", "2026-01-03"]


def test_sample_run_never_overwrites_real_history(tmp_path, monkeypatch):
    use_yahoo(tmp_path, monkeypatch)
    run_yahoo(tmp_path, "2026-01-01")
    before = {p.name: p.read_bytes() for p in (tmp_path / "data").iterdir()}
    code = app.main(["--source", "sample", "--data-dir", str(tmp_path / "data"), "--date", "2026-01-02", "--dry-run"])
    assert code == 1
    assert {p.name: p.read_bytes() for p in (tmp_path / "data").iterdir()} == before


def test_same_change_is_announced_once_a_day(tmp_path, monkeypatch):
    price = use_yahoo(tmp_path, monkeypatch)
    sent, down = [], []
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.example/x")
    monkeypatch.setattr(app.notify, "send", lambda text, **_: (sent.append(text), list(down))[1])
    run_yahoo(tmp_path, "2026-01-01")
    price["value"] = 900
    run_yahoo(tmp_path, "2026-01-02", "--dry-run")  # 確認だけの実行は「知らせた」に数えない
    down.append("Slack")
    run_yahoo(tmp_path, "2026-01-02")  # 送信に失敗したときも数えない
    down.clear()
    run_yahoo(tmp_path, "2026-01-02")
    assert len(sent) == 2
    run_yahoo(tmp_path, "2026-01-02")
    assert len(sent) == 2  # 知らせ済み
    price["value"] = 800
    run_yahoo(tmp_path, "2026-01-02")
    assert len(sent) == 3 and "800円" in sent[-1]  # 同じ日でも、新しい変動は知らせる


def test_removed_product_leaves_the_latest_sheet_but_stays_in_history(tmp_path, monkeypatch):
    use_yahoo(tmp_path, monkeypatch, ids=("a", "b"))
    run_yahoo(tmp_path, "2026-01-01")
    use_yahoo(tmp_path, monkeypatch, ids=("a",))
    sent = capture_sheet(monkeypatch)
    run_yahoo(tmp_path, "2026-01-02")
    latest, history = sent[-1][1]["tabs"]
    assert [row[0] for row in latest["rows"][1:]] == ["商品a"]
    assert "商品b" in [row[1] for row in history["rows"]]
    assert json.loads((tmp_path / "data" / "meta.json").read_text(encoding="utf-8"))["watched"] == ["a"]


def test_long_history_is_trimmed_to_what_the_receiver_accepts():
    records = [Record(f"{i:06d}", "a", "商品a", 1000, True) for i in range(20050)]
    history = app.sheet_tabs(records, {"a"})[1]["rows"]
    assert len(history) == 20000
    assert history[1][0] == "000051" and history[-1][0] == "020049"  # 新しい方を残す
