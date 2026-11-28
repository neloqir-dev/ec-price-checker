# 競合価格チェッカー

ネットショップを運営している方の、**毎朝の「競合の価格と在庫の見回り」を自動にする**仕組みです。
商品ページを1つずつ開いて価格を確かめ、表に書き写す作業がなくなります。
値下げ・値上げ・在庫切れ・入荷があった商品だけが、SlackやDiscordに届きます。

[![テスト](https://github.com/neloqir-dev/ec-price-checker/actions/workflows/test.yml/badge.svg)](https://github.com/neloqir-dev/ec-price-checker/actions/workflows/test.yml)

## デモ画面

**https://neloqir-dev.github.io/ec-price-checker/**

画面上部の「見張りたい商品を足してみる」に商品ページのURLや商品名を入れると、監視に追加する流れを試せます(デモ用の架空の価格で再現します)。

> デモ画面・スクリーンショット・出力サンプルのデータは、すべて説明用の**架空のデータ**です。商品名・店舗名・価格は実在のものではありません。

| パソコン | スマートフォン |
| --- | --- |
| ![パソコンでの一覧画面](docs/images/screenshot-desktop.png) | ![スマートフォンでの一覧画面](docs/images/screenshot-mobile.png) |

<!-- 操作の様子(GIF)をここに追加します: docs/images/demo.gif -->
<!-- ![操作の様子](docs/images/demo.gif) -->

## できること

- **監視する商品を、設定ファイルに書くだけで指定**できます(キーワード、またはJANコード)
- **毎朝1回、価格と在庫を自動で記録**します
- **前回から変わった商品だけを通知**します(値下げ・値上げ・在庫切れ・入荷)
- **価格の推移をグラフで確認**できます。スマートフォンでも見やすい画面です
- **履歴をCSVで保存**できます。Excelでそのまま開けます
- パソコンをつけておく必要はありません。月額のサーバー費用もかかりません

## 出力サンプル

### 通知(Slack / Discord)

```
【競合価格チェッカー】2026-11-12 変動 2件
▼ 値下げ 【サンプル】プロテイン バニラ味 1kg:4,310円 → 4,140円(-170円)/サンプル商店A
✕ 在庫切れ 【サンプル】ワイヤレスイヤホン:5,740円/サンプル商店C
一覧画面: https://neloqir-dev.github.io/ec-price-checker/
```

変動がない日は通知しません。

### 履歴(CSV)

全体は [sample/history.csv](sample/history.csv) にあります。

| 日付 | 商品ID | 商品名 | 価格 | 在庫 | 店舗名 | 商品URL |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-11-11 | protein-vanilla-1kg | 【サンプル】プロテイン バニラ味 1kg | 4310 | あり | サンプル商店A | |
| 2026-11-12 | protein-vanilla-1kg | 【サンプル】プロテイン バニラ味 1kg | 4140 | あり | サンプル商店A | |
| 2026-11-12 | wireless-earphones | 【サンプル】ワイヤレスイヤホン | 5740 | なし | サンプル商店C | |

記録するのは「在庫がある中での最安値」と、その店舗です。全店で在庫切れのときは、在庫切れとして記録します。

## 仕組み

```mermaid
flowchart LR
    A["設定ファイル<br>監視する商品"] --> B["毎朝6時ごろ<br>自動で起動"]
    B --> C["公式APIから<br>価格と在庫を取得"]
    C --> D["履歴に追記<br>(CSV)"]
    D --> E["前回と比べる"]
    E -->|変動あり| F["Slack / Discord<br>に通知"]
    D --> G["一覧画面<br>グラフ・CSV保存"]
```

GitHub の無料の機能だけで動きます。常時動かすサーバーやデータベースは使っていません。

### 運用面の工夫

| 項目 | 内容 |
| --- | --- |
| 定期実行 | GitHub Actions が毎朝6時ごろ(日本時間)に起動します。混雑により数分〜数十分遅れることがあります |
| 再試行 | 通信に失敗したら、2秒・4秒と間隔を広げて3回まで自動でやり直します |
| 失敗時の通知 | やり直しても取得できなかった商品は、商品名と理由を通知に載せます。画面の上部にも表示します |
| 一部が失敗しても止まらない | 1つの商品で失敗しても、ほかの商品の記録は続けます |
| 記録の重複防止 | 同じ日に2回動いても、履歴の行は増えません |
| ログ | 実行のたびに、成功・失敗・変動の件数を `docs/data/run_log.csv` に残します。詳しい記録は GitHub Actions の画面で確認できます |
| 秘密情報の管理 | APIのIDや通知先のURLはコードに書かず、GitHub Secrets で管理します |
| 自動テスト | コードを変更するたびに、テストが自動で走ります |

## 規約の順守と、相手サーバーへの配慮

- **公式APIだけを使います。** 取得元は [Yahoo!ショッピング 商品検索API](https://developer.yahoo.co.jp/webapi/shopping/v3/itemsearch.html) です。商品ページを機械的に読み取る方法(スクレイピング)は使っていません
- **アクセス間隔を空けています。** APIの制限は「1秒に1回まで」ですが、1.5秒以上空けて、1商品につき1回だけ問い合わせます。実行は1日1回です
- **保存する情報は最小限です。** 価格・在庫の有無・店舗名・商品ページのURLだけを記録し、商品説明や画像は保存しません
- **クレジットを表示します。** 実データを表示するときは、Yahoo! JAPAN が定める表記を画面の下に表示します
- **公開デモは架空のデータです。** 実在の店舗の価格履歴は公開していません。APIのIDを登録すると、実データの記録に切り替わります
- 楽天市場のAPIは、規約上の利用目的がこの用途と合わないため、対象にしていません

実際の業務で使う場合は、利用者ご自身のAPI登録と、提供元の利用条件(商用利用の扱いなど)の確認が必要です。

## セットアップ手順

### 1. まず手元で試す(APIの登録は不要)

Python 3.12 以上が必要です。追加のライブラリは不要です。

```bash
git clone https://github.com/neloqir-dev/ec-price-checker.git
cd ec-price-checker
PYTHONPATH=src python -m price_checker.main --source sample --data-dir trial --dry-run
```

架空のデータで処理が一通り動き、`trial` フォルダに履歴のCSVができます。確認が済んだら `trial` フォルダは削除してください。

### 2. 実際の商品を監視する

1. [Yahoo!デベロッパーネットワーク](https://developer.yahoo.co.jp/)でアプリケーションを登録し、Client ID を発行します
2. `.env.example` を `.env` という名前でコピーし、Client ID と通知先のURLを書きます
3. `config/products.toml` に、監視したい商品を書きます

   ```toml
   [[products]]
   id = "coffee-1kg"
   name = "コーヒー豆 1kg"
   jan_code = "4900000000000"
   ```

4. 動かします(`--dry-run` を付けると、通知を送らずに内容だけ確認できます)

   ```bash
   PYTHONPATH=src python -m price_checker.main --dry-run
   python -m http.server 8000 --directory docs
   ```

   ブラウザで http://localhost:8000 を開くと、一覧画面で結果を確認できます。

### 3. GitHub上で毎朝動かす

1. リポジトリの Settings → Secrets and variables → Actions で、次を登録します

   | 種類 | 名前 | 内容 |
   | --- | --- | --- |
   | Secret | `YAHOO_APP_ID` | Yahoo! の Client ID |
   | Secret | `SLACK_WEBHOOK_URL` | Slackの通知先(使う場合) |
   | Secret | `DISCORD_WEBHOOK_URL` | Discordの通知先(使う場合) |
   | Variable | `SITE_URL` | 一覧画面のURL(通知に載せる場合) |

   `YAHOO_APP_ID` を登録すると、翌朝から自動取得が始まります。未登録の間は取得を行わず、画面にはサンプルデータが表示されます。最初の取得のときに、サンプルの履歴は自動で消え、実データだけが記録されます。

2. Settings → Pages で、公開元を「main ブランチの /docs フォルダ」にします
3. Actions の「毎朝の価格取得」から「Run workflow」を押すと、すぐに1回動かせます

### テストの実行

```bash
pip install pytest
pytest
```

## 同様の仕組みの構築をお受けします

「自社の商品で使いたい」「別のモールや自社サイトも対象にしたい」「通知先をメールやLINEにしたい」といったご相談を承ります。

- 連絡先: [info@neloqir.com](mailto:info@neloqir.com)
- ほかの作品: [https://neloqir-dev.github.io/](https://neloqir-dev.github.io/)

## ライセンス

[MIT License](LICENSE)
