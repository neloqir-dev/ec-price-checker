import urllib.error

from price_checker.history import Change, Record
from price_checker.notify import DISCORD_LIMIT, build_message, send


def change(kind, before, after, name="コーヒー豆"):
    in_stock_before = kind != "restocked"
    in_stock_after = kind != "out_of_stock"
    return Change(
        kind,
        Record("2026-01-01", "p1", name, before, in_stock_before, "店舗A"),
        Record("2026-01-02", "p1", name, after, in_stock_after, "店舗B"),
    )


def test_no_message_when_nothing_happened():
    assert build_message("2026-01-02", [], []) is None


def test_message_lists_changes_failures_and_link():
    message = build_message(
        "2026-01-02",
        [change("price_up", 1000, 1100), change("price_down", 2480, 2380), change("out_of_stock", 500, 500)],
        [("イヤホン", "HTTP 500")],
        "https://example.github.io/ec-price-checker/",
    )
    lines = message.splitlines()
    assert lines[0] == "【競合価格チェッカー】2026-01-02 変動 3件"
    assert lines[1] == "▼ 値下げ コーヒー豆:2,480円 → 2,380円(-100円)/店舗B"
    assert lines[2] == "▲ 値上げ コーヒー豆:1,000円 → 1,100円(+100円)/店舗B"
    assert lines[3].startswith("✕ 在庫切れ")
    assert "・イヤホン(HTTP 500)" in lines
    assert lines[-1] == "一覧画面: https://example.github.io/ec-price-checker/"


def test_failures_alone_still_produce_a_message():
    message = build_message("2026-01-02", [], [("イヤホン", "タイムアウト")])
    assert "取得できなかった商品 1件" in message


def test_send_posts_to_both_services_with_their_formats():
    sent = []
    failed = send(
        "本文",
        slack_url="https://hooks.slack.example/x",
        discord_url="https://discord.example/y",
        post_json=lambda url, payload: sent.append((url, payload)),
    )
    assert failed == []
    assert sent == [
        ("https://hooks.slack.example/x", {"text": "本文"}),
        ("https://discord.example/y", {"content": "本文", "allowed_mentions": {"parse": []}}),
    ]


def test_send_without_destinations_does_nothing():
    assert send("本文", post_json=lambda *_: (_ for _ in ()).throw(AssertionError)) == []


def test_long_message_is_shortened_for_discord():
    sent = []
    send("あ" * 3000, discord_url="https://discord.example/y", post_json=lambda u, p: sent.append(p))
    assert len(sent[0]["content"]) < 2000
    assert sent[0]["content"].startswith("あ" * DISCORD_LIMIT)


def test_failed_destination_is_reported_and_others_still_receive():
    sent = []

    def post_json(url, payload):
        if "slack" in url:
            raise urllib.error.URLError("down")
        sent.append(url)

    failed = send(
        "本文",
        slack_url="https://hooks.slack.example/x",
        discord_url="https://discord.example/y",
        post_json=post_json,
        sleep=lambda _: None,
    )
    assert failed == ["Slack"]
    assert sent == ["https://discord.example/y"]


def test_price_move_while_out_of_stock_says_so():
    before = Record("2026-01-01", "p1", "コーヒー豆", 1000, False, "店舗A")
    after = Record("2026-01-02", "p1", "コーヒー豆", 800, False, "店舗A")
    line = build_message("2026-01-02", [Change("price_down", before, after)], []).splitlines()[1]
    assert line == "▼ 値下げ コーヒー豆:1,000円 → 800円(-200円)/店舗A ※在庫切れのまま"


def test_shop_names_cannot_call_everyone():
    sent = []
    send(
        "店 @everyone <!channel> A&B",
        slack_url="https://hooks.slack.example/x",
        discord_url="https://discord.example/y",
        post_json=lambda url, payload: sent.append(payload),
    )
    assert sent[0] == {"text": "店 @everyone &lt;!channel&gt; A&amp;B"}
    assert sent[1]["allowed_mentions"] == {"parse": []}
