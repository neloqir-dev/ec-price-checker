import json
import urllib.error

from price_checker import main as app
from price_checker.config import Product
from price_checker.history import read_history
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
