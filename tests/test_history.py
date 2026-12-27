import csv

from price_checker.history import (
    FIELDS,
    Record,
    detect_changes,
    merge,
    previous_record,
    read_history,
    write_history,
)


def rec(date, price, in_stock=True, product_id="p1"):
    return Record(date, product_id, "商品, \"特価\"", price, in_stock, "店舗A", "https://example.com/a")


def test_write_and_read_round_trip(tmp_path):
    path = tmp_path / "data" / "history.csv"
    records = [rec("2026-01-02", 1000), rec("2026-01-01", 1100, in_stock=False)]
    write_history(path, records)

    assert read_history(path) == sorted(records, key=lambda r: r.date)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # Excelで文字化けしないためのBOM
    assert raw.decode("utf-8-sig").splitlines()[0] == ",".join(FIELDS)


def test_read_missing_file_returns_empty(tmp_path):
    assert read_history(tmp_path / "none.csv") == []


def test_merge_replaces_same_day_rows():
    history = [rec("2026-01-01", 1000), rec("2026-01-02", 1000)]
    merged = merge(history, [rec("2026-01-02", 900)])
    assert len(merged) == 2
    assert [r.price for r in merged if r.date == "2026-01-02"] == [900]


def test_previous_record_ignores_same_day_and_other_products():
    history = [rec("2026-01-01", 1000), rec("2026-01-03", 800), rec("2026-01-02", 500, product_id="p2")]
    assert previous_record(history, "p1", "2026-01-03").price == 1000
    assert previous_record(history, "p3", "2026-01-03") is None


def kinds(history, new):
    return [c.kind for c in detect_changes(history, new)]


def test_detects_price_down_and_up():
    history = [rec("2026-01-01", 1000)]
    assert kinds(history, [rec("2026-01-02", 900)]) == ["price_down"]
    assert kinds(history, [rec("2026-01-02", 1100)]) == ["price_up"]


def test_no_change_and_first_record_are_not_reported():
    history = [rec("2026-01-01", 1000)]
    assert kinds(history, [rec("2026-01-02", 1000)]) == []
    assert kinds([], [rec("2026-01-02", 1000)]) == []


def test_detects_stock_changes():
    assert kinds([rec("2026-01-01", 1000)], [rec("2026-01-02", 1000, in_stock=False)]) == ["out_of_stock"]
    assert kinds([rec("2026-01-01", 1000, in_stock=False)], [rec("2026-01-02", 950)]) == ["restocked"]


def test_rerun_on_same_day_compares_with_previous_day():
    history = [rec("2026-01-01", 1000), rec("2026-01-02", 900)]
    changes = detect_changes(history, [rec("2026-01-02", 900)])
    assert [(c.kind, c.price_diff) for c in changes] == [("price_down", -100)]


def test_text_that_looks_like_a_formula_is_neutralized_in_the_csv(tmp_path):
    path = tmp_path / "history.csv"
    names = ['=HYPERLINK("http://x.example","店")', "+81店", "-店", "@店", "\t=1+1", "普通の店", "-200"]
    records = [Record(f"2026-01-0{i}", "p1", name, 1000, True, name, "") for i, name in enumerate(names, start=1)]
    write_history(path, records)

    with open(path, encoding="utf-8-sig", newline="") as f:
        cells = [row["店舗名"] for row in csv.DictReader(f)]
    assert cells == ["'" + name for name in names[:5]] + ["普通の店", "-200"]
    assert read_history(path) == records  # 読み戻すと、元の文字のまま
