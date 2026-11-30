const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const Logic = require("../../docs/logic.js");

const csv = (rows) => "﻿日付,商品ID,商品名,価格,在庫,店舗名,商品URL\n" + rows.join("\n") + "\n";
const products = () => Logic.groupByProduct(Logic.toRecords(csv([
  "2026-01-01,a,りんご,1000,あり,A店,",
  "2026-01-02,a,りんご,900,あり,B店,",
  "2026-01-03,a,りんご,950,あり,B店,",
  "2026-01-01,b,みかん,500,あり,A店,",
  "2026-01-02,b,みかん,500,あり,A店,",
  "2026-01-03,b,みかん,500,なし,A店,",
  "2026-01-01,c,ぶどう,2000,あり,C店,",
  "2026-01-02,c,ぶどう,2000,あり,C店,",
  "2026-01-03,c,ぶどう,1800,あり,C店,",
])));

test("先頭のBOMと、引用符で囲んだ欄を読める", () => {
  const records = Logic.toRecords("﻿日付,商品ID,商品名,価格,在庫,店舗名,商品URL\n2026-01-01,a,\"お茶, 2L \"\"特選\"\"\",300,あり,A店,\n");
  assert.equal(records[0].name, 'お茶, 2L "特選"');
  assert.equal(records[0].price, 300);
  assert.equal(records[0].inStock, true);
});

test("前回との差と、在庫の変化を出す", () => {
  const [a, b, c] = products();
  assert.deepEqual([a.diff, a.stockChanged], [50, false]);
  assert.deepEqual([b.diff, b.stockChanged], [0, true]);
  assert.deepEqual([c.diff, c.stockChanged], [-200, false]);
});

test("期間内の最安・最高・平均と、いまの位置を出す", () => {
  const s = Logic.stats(products()[0].history);
  assert.deepEqual([s.current, s.min, s.minDate, s.max, s.maxDate, s.average], [950, 900, "2026-01-02", 1000, "2026-01-01", 950]);
  assert.equal(s.position, 0.5);
  assert.equal(Logic.stats(products()[1].history).position, 0.5); // 値段が動いていなければ真ん中
  assert.equal(Logic.view(products()[0], 2).length, 2);
  assert.equal(Logic.view(products()[0], 0).length, 3);
});

test("価格か在庫が動いた日だけを、新しい順に出す", () => {
  assert.deepEqual(Logic.changeDays(products()[0].history).map((d) => [d.date, d.diff]), [["2026-01-03", 50], ["2026-01-02", -100]]);
  assert.deepEqual(Logic.changeDays(products()[1].history), [
    { date: "2026-01-03", price: 500, diff: 0, inStock: false, stock: "在庫切れ" },
  ]);
});

test("しぼり込みと、件数", () => {
  const list = products();
  assert.deepEqual(Logic.counts(list), { all: 3, down: 1, up: 1, out: 1 });
  assert.deepEqual(Logic.filterProducts(list, "down", "").map((p) => p.id), ["c"]);
  assert.deepEqual(Logic.filterProducts(list, "out", "").map((p) => p.id), ["b"]);
  assert.deepEqual(Logic.filterProducts(list, "all", " ミカン ").map((p) => p.id), []); // カタカナは別の文字として扱う
  assert.deepEqual(Logic.filterProducts(list, "all", "みか ん").map((p) => p.id), ["b"]);
  assert.deepEqual(Logic.filterProducts(list, "all", "c店").map((p) => p.id), ["c"]); // 店舗名でもさがせる
});

test("並べ方", () => {
  const list = products();
  assert.deepEqual(Logic.sortProducts(list, "moved").map((p) => p.id), ["c", "b", "a"]);
  assert.deepEqual(Logic.sortProducts(list, "drop").map((p) => p.id), ["c", "b", "a"]);
  assert.deepEqual(Logic.sortProducts(list, "cheap").map((p) => p.id), ["b", "a", "c"]);
  assert.deepEqual(list.map((p) => p.id), ["a", "b", "c"]); // 元の並びは変えない
});

test("店舗ごとの価格に、最安との差を付ける。在庫切れの店は差を出さない", () => {
  const rows = Logic.shopRows([
    { shop: "B店", price: 1000, in_stock: true },
    { shop: "C店", price: 1200, in_stock: true },
    { shop: "A店", price: 900, in_stock: false },
  ]);
  assert.deepEqual(rows.map((r) => [r.shop, r.gap, r.cheapest]), [["B店", 0, true], ["C店", 200, false], ["A店", null, false]]);
  assert.deepEqual(Logic.shopRows(undefined), []);
  assert.equal(Logic.shopRows([{ shop: "A店", price: 900, in_stock: false }])[0].gap, null);
});

test("通知の見本は、通知を作るプログラムと同じ書き方になる", () => {
  const [a, b, c] = products();
  assert.equal(Logic.notifyLine(a), "▲ 値上げ りんご:900円 → 950円(+50円)/B店");
  assert.equal(Logic.notifyLine(b), "✕ 在庫切れ みかん:500円/A店");
  assert.equal(Logic.notifyLine(c), "▼ 値下げ ぶどう:2,000円 → 1,800円(-200円)/C店");
  const same = Logic.groupByProduct(Logic.toRecords(csv(["2026-01-01,d,なし,100,あり,A店,", "2026-01-02,d,なし,100,あり,A店,"])))[0];
  assert.equal(Logic.notifyLine(same), null);
});

test("公開しているサンプルの履歴と、店舗ごとの価格が食い違っていない", () => {
  const list = Logic.groupByProduct(Logic.toRecords(fs.readFileSync(path.join(__dirname, "../../docs/data/history.csv"), "utf8")));
  const shops = JSON.parse(fs.readFileSync(path.join(__dirname, "../../docs/data/shops.json"), "utf8")).products;
  assert.ok(list.length >= 6);
  for (const product of list) {
    const entry = shops[product.id];
    assert.ok(entry, product.id);
    assert.equal(entry.date, product.latest.date);
    assert.equal(entry.shops[0].price, product.latest.price);
    assert.equal(entry.shops[0].shop, product.latest.shop);
  }
});

test("画面が使う部品が、ページにそろっている", () => {
  const html = fs.readFileSync(path.join(__dirname, "../../docs/index.html"), "utf8");
  const app = fs.readFileSync(path.join(__dirname, "../../docs/app.js"), "utf8") + fs.readFileSync(path.join(__dirname, "../../docs/demo.js"), "utf8");
  for (const m of app.matchAll(/\$\("([a-z-]+)"\)|getElementById\("([a-z-]+)"\)/g)) {
    const id = m[1] || m[2];
    assert.ok(html.includes(`id="${id}"`), id);
  }
});
