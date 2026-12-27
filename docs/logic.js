// 画面とテストの両方から使う、計算と判断の部分。
// ブラウザでは window.PriceLogic、Node.js では require で読み込む。
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.PriceLogic = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function parseCsv(text) {
    var rows = [];
    var row = [];
    var field = "";
    var quoted = false;
    for (var i = 0; i < text.length; i++) {
      var c = text[i];
      if (quoted) {
        if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
        else if (c === '"') { quoted = false; }
        else { field += c; }
      } else if (c === '"') {
        quoted = true;
      } else if (c === ",") {
        row.push(field); field = "";
      } else if (c === "\n" || c === "\r") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(field); field = "";
        if (row.length > 1 || row[0] !== "") rows.push(row);
        row = [];
      } else {
        field += c;
      }
    }
    if (field !== "" || row.length) { row.push(field); rows.push(row); }
    return rows;
  }

  // CSVでは、式として動く文字の先頭に ' を付けてある(history.py)。画面では元の文字に戻す
  function plain(text) { return /^'[=+\-@\t\r\n]/.test(text || "") ? text.slice(1) : text; }

  function toRecords(text) {
    var rows = parseCsv(text.replace(/^﻿/, ""));
    var head = rows.shift() || [];
    var col = {};
    head.forEach(function (name, i) { col[name] = i; });
    return rows.map(function (r) {
      return {
        date: r[col["日付"]],
        id: r[col["商品ID"]],
        name: plain(r[col["商品名"]]),
        price: Number(r[col["価格"]]),
        inStock: r[col["在庫"]] === "あり",
        shop: plain(r[col["店舗名"]]) || "",
        url: plain(r[col["商品URL"]]) || ""
      };
    });
  }

  function groupByProduct(records) {
    var map = Object.create(null); // 商品IDが "constructor" などでも、もとからある名前とぶつからない
    var order = [];
    records.forEach(function (r) {
      if (!map[r.id]) { map[r.id] = []; order.push(r.id); }
      map[r.id].push(r);
    });
    return order.map(function (id) {
      var history = map[id].sort(function (a, b) { return a.date < b.date ? -1 : 1; });
      var latest = history[history.length - 1];
      var previous = history.length > 1 ? history[history.length - 2] : null;
      return {
        id: id,
        name: latest.name,
        history: history,
        latest: latest,
        previous: previous,
        diff: previous ? latest.price - previous.price : 0,
        stockChanged: previous ? latest.inStock !== previous.inStock : false
      };
    });
  }

  function moved(product) { return product.diff !== 0 || product.stockChanged; }

  // 設定ファイルから外した商品を除く(履歴のCSVには残っている)。一覧が書かれていない古い記録では、すべて出す
  function watchedOnly(products, watched) {
    if (!Array.isArray(watched)) return products;
    return products.filter(function (p) { return watched.indexOf(p.id) !== -1; });
  }

  // 最後の記録から数えて、期間(日数)に入る履歴。記録のない日があっても、日付で切る。0 はすべて
  function view(product, period) {
    if (!period) return product.history;
    var from = new Date(product.latest.date + "T00:00:00Z");
    from.setUTCDate(from.getUTCDate() - period + 1);
    var first = from.toISOString().slice(0, 10);
    return product.history.filter(function (r) { return r.date >= first; });
  }

  // 期間内の、現在・最安・最高・平均。最安と最高は、最後にその値段だった日を添える。
  // 最安・最高・平均は、買えた日(在庫あり)だけで出す。1日も買えなかったときは、すべての日で出す
  function stats(records) {
    var available = records.filter(function (r) { return r.inStock; });
    if (!available.length) available = records;
    var min = available[0], max = available[0], sum = 0;
    available.forEach(function (r) {
      if (r.price <= min.price) min = r;
      if (r.price >= max.price) max = r;
      sum += r.price;
    });
    var current = records[records.length - 1];
    return {
      current: current.price,
      min: min.price, minDate: min.date,
      max: max.price, maxDate: max.date,
      average: Math.round(sum / available.length),
      // 最安を0、最高を1としたときの、今の値段の位置(幅がなければ真ん中。在庫切れの日の値段が幅の外なら、端に置く)
      position: max.price === min.price ? 0.5 : Math.min(1, Math.max(0, (current.price - min.price) / (max.price - min.price)))
    };
  }

  // 価格か在庫が動いた日だけを、新しい順に取り出す
  function changeDays(records) {
    var out = [];
    for (var i = 1; i < records.length; i++) {
      var before = records[i - 1], now = records[i];
      if (now.price === before.price && now.inStock === before.inStock) continue;
      out.push({
        date: now.date,
        price: now.price,
        diff: now.price - before.price,
        inStock: now.inStock,
        stock: now.inStock === before.inStock ? "" : (now.inStock ? "入荷" : "在庫切れ")
      });
    }
    return out.reverse();
  }

  var FILTERS = {
    all: function () { return true; },
    down: function (p) { return p.diff < 0; },
    up: function (p) { return p.diff > 0; },
    out: function (p) { return !p.latest.inStock; }
  };

  function normalize(text) {
    return String(text || "").toLowerCase().replace(/[\s　]+/g, "");
  }

  function filterProducts(products, filter, query) {
    var test = FILTERS[filter] || FILTERS.all;
    var q = normalize(query);
    return products.filter(function (p) {
      return test(p) && (!q || normalize(p.name).indexOf(q) !== -1 || normalize(p.latest.shop).indexOf(q) !== -1);
    });
  }

  function counts(products) {
    var out = {};
    Object.keys(FILTERS).forEach(function (key) { out[key] = products.filter(FILTERS[key]).length; });
    return out;
  }

  var SORTS = {
    // 動きのあった商品を先に。その中では、値下がりの大きい順
    moved: function (a, b) { return (moved(b) - moved(a)) || (a.diff - b.diff); },
    // 値下がりの割合が大きい順
    drop: function (a, b) { return rate(a) - rate(b); },
    cheap: function (a, b) { return a.latest.price - b.latest.price; },
    name: function (a, b) { return a.name.localeCompare(b.name, "ja"); }
  };

  function rate(product) {
    return product.previous ? product.diff / product.previous.price : 0;
  }

  function sortProducts(products, key) {
    return products.slice().sort(SORTS[key] || SORTS.moved);
  }

  // 店舗ごとの価格に、いちばん安い「在庫あり」の店との差を付ける
  function shopRows(shops) {
    var inStock = (shops || []).filter(function (s) { return s.in_stock; });
    var base = inStock.length ? Math.min.apply(null, inStock.map(function (s) { return s.price; })) : null;
    return (shops || []).map(function (s) {
      return {
        shop: s.shop,
        price: s.price,
        inStock: !!s.in_stock,
        url: s.url || "",
        gap: base === null || !s.in_stock ? null : s.price - base,
        cheapest: base !== null && s.in_stock && s.price === base
      };
    });
  }

  function yen(n) { return Number(n).toLocaleString("ja-JP") + "円"; }

  // 通知に載る1行。通知を作るプログラム(notify.py)と同じ書き方にしてある
  function notifyLine(product) {
    if (!product.previous) return null;
    var now = product.latest, before = product.previous;
    var shop = now.shop ? "/" + now.shop : "";
    if (product.stockChanged && !now.inStock) return "✕ 在庫切れ " + product.name + ":" + yen(now.price) + shop;
    if (product.stockChanged && now.inStock) {
      return "○ 入荷 " + product.name + ":" + yen(now.price) +
        (product.diff !== 0 ? "(前回 " + yen(before.price) + ")" : "") + shop;
    }
    if (product.diff === 0) return null;
    return (product.diff < 0 ? "▼ 値下げ " : "▲ 値上げ ") + product.name + ":" + yen(before.price) + " → " +
      yen(now.price) + "(" + (product.diff > 0 ? "+" : "-") + yen(Math.abs(product.diff)) + ")" + shop + (now.inStock ? "" : " ※在庫切れのまま");
  }

  return {
    parseCsv: parseCsv,
    toRecords: toRecords,
    groupByProduct: groupByProduct,
    moved: moved,
    watchedOnly: watchedOnly,
    view: view,
    stats: stats,
    changeDays: changeDays,
    filterProducts: filterProducts,
    counts: counts,
    sortProducts: sortProducts,
    shopRows: shopRows,
    notifyLine: notifyLine,
    yen: yen
  };
});
