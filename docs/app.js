// 一覧画面:data/ の履歴・店舗ごとの価格・取得の記録を読み込んで表示する。
// 計算と判断は logic.js にあり、ここは表示だけを受け持つ。
(function () {
  "use strict";
  var Logic = window.PriceLogic;

  // Yahoo! JAPAN の規定のクレジット表示(改変しないこと)
  var YAHOO_CREDIT =
    "<!-- Begin Yahoo! JAPAN Web Services Attribution Snippet -->\n" +
    '<span style="margin:15px 15px 15px 15px"><a href="https://developer.yahoo.co.jp/sitemap/">Webサービス by Yahoo! JAPAN</a></span>\n' +
    "<!-- End Yahoo! JAPAN Web Services Attribution Snippet -->";

  var DAYS_SHOWN = 6;
  var state = {
    products: [], shops: {}, meta: {},
    filter: "all", query: "", sort: "moved", period: 90,
    selected: null, allDays: false, chart: null
  };

  function $(id) { return document.getElementById(id); }
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function num(n) { return Number(n).toLocaleString("ja-JP"); }
  function shortDate(iso) { var p = iso.split("-"); return Number(p[1]) + "/" + Number(p[2]); }
  function isSafeUrl(url) { return /^https:\/\//.test(url); }
  function isWide() { return window.matchMedia("(min-width: 62rem)").matches; }
  function periodLabel() { return state.period ? state.period + "日" : "全期間"; }

  // 前回からの動き。矢印と色に加えて、言葉でも伝える
  function deltaNode(product, tag) {
    var node = el(tag || "span", "delta");
    if (!product.previous) { node.textContent = "初回の記録"; node.classList.add("delta-flat"); return node; }
    if (product.stockChanged && !product.latest.inStock) { node.textContent = "在庫切れに"; node.classList.add("delta-flat"); return node; }
    if (product.diff === 0) {
      node.textContent = product.stockChanged ? "入荷" : "変わらず";
      node.classList.add("delta-flat");
      return node;
    }
    var up = product.diff > 0;
    var rate = Math.abs(product.diff / product.previous.price * 100).toFixed(1);
    node.classList.add(up ? "delta-up" : "delta-down");
    node.appendChild(el("span", "delta-arrow", up ? "▲" : "▼"));
    node.appendChild(document.createTextNode(num(Math.abs(product.diff)) + "円"));
    node.appendChild(el("span", "delta-rate", (up ? "+" : "-") + rate + "%"));
    node.setAttribute("aria-label", (up ? "値上がり " : "値下がり ") + num(Math.abs(product.diff)) + "円、" + rate + "パーセント");
    return node;
  }

  function stockBadge(inStock) {
    return el("span", "badge " + (inStock ? "badge-in" : "badge-out"), inStock ? "在庫あり" : "在庫切れ");
  }

  // ---------- 一覧 ----------
  function buildRow(product) {
    var s = Logic.stats(Logic.view(product, state.period));
    var li = el("li", "row-item");
    var button = el("button", "row");
    button.type = "button";
    button.setAttribute("aria-expanded", String(state.selected === product.id));
    button.setAttribute("aria-controls", "detail");
    if (state.selected === product.id) button.classList.add("is-selected");
    if (product.demo) button.classList.add("is-demo");

    var name = el("span", "row-name");
    name.appendChild(el("span", "row-title", product.name));
    name.appendChild(el("span", "row-shop", product.demo ? "デモで追加(架空の値段)" : (product.latest.shop ? "最安の店 " + product.latest.shop : "")));
    button.appendChild(name);

    var price = el("span", "row-price", num(product.latest.price));
    price.appendChild(el("small", "", "円"));
    button.appendChild(price);

    button.appendChild(deltaNode(product));

    var range = el("span", "range");
    range.setAttribute("role", "img");
    range.setAttribute("aria-label", periodLabel() + "の最安 " + num(s.min) + "円、最高 " + num(s.max) + "円");
    var bar = el("span", "range-bar");
    var dot = el("span", "range-dot");
    dot.style.left = (s.position * 100) + "%";
    bar.appendChild(dot);
    range.appendChild(bar);
    var ends = el("span", "range-ends");
    ends.appendChild(el("span", "", num(s.min)));
    ends.appendChild(el("span", "", num(s.max)));
    range.appendChild(ends);
    button.appendChild(range);

    button.appendChild(stockBadge(product.latest.inStock));

    button.addEventListener("click", function () {
      // 狭い画面では、同じ行をもう一度押すと閉じる
      state.selected = (!isWide() && state.selected === product.id) ? null : product.id;
      state.allDays = false;
      render();
      if (state.selected && !isWide()) li.scrollIntoView({ block: "start", behavior: "smooth" });
    });
    li.appendChild(button);
    return li;
  }

  function shownProducts() {
    return Logic.sortProducts(Logic.filterProducts(state.products, state.filter, state.query), state.sort);
  }

  function render() {
    var shown = shownProducts();
    var rows = $("rows");
    var detail = $("detail");
    // 行を作り直す前に、詳細の欄を一覧の外へ出しておく(消してしまわないため)
    document.querySelector(".split").appendChild(detail);
    rows.textContent = "";

    if (isWide() && !shown.some(function (p) { return p.id === state.selected; })) {
      state.selected = shown.length ? shown[0].id : null;
    }
    var selectedItem = null;
    shown.forEach(function (product) {
      var li = buildRow(product);
      if (product.id === state.selected) selectedItem = li;
      rows.appendChild(li);
    });
    $("empty").hidden = shown.length > 0;
    $("range-head").textContent = periodLabel() + "の幅";

    var product = state.products.filter(function (p) { return p.id === state.selected; })[0];
    if (!product || !selectedItem) {
      detail.hidden = true;
      destroyChart();
      return;
    }
    // 狭い画面では、選んだ行のすぐ下に開く。広い画面では右の欄に出す
    if (!isWide()) selectedItem.appendChild(detail);
    detail.hidden = false;
    renderDetail(product);
  }

  // ---------- 詳細 ----------
  function destroyChart() {
    if (state.chart) { state.chart.destroy(); state.chart = null; }
  }

  function cells(tr, values) {
    values.forEach(function (value, i) {
      var cell = el(i === 0 ? "th" : "td");
      if (i === 0) cell.scope = "row";
      if (value && value.nodeType) cell.appendChild(value); else cell.textContent = value;
      tr.appendChild(cell);
    });
    return tr;
  }

  function signed(diff) {
    if (diff === 0) return "—";
    return (diff > 0 ? "+" : "-") + num(Math.abs(diff)) + "円";
  }

  function renderDetail(product) {
    var records = Logic.view(product, state.period);
    var s = Logic.stats(records);

    $("detail-name").textContent = product.name;
    var stock = $("detail-stock");
    stock.className = "badge " + (product.latest.inStock ? "badge-in" : "badge-out");
    stock.textContent = product.latest.inStock ? "在庫あり" : "在庫切れ";

    var price = $("detail-price");
    price.textContent = num(product.latest.price);
    price.appendChild(el("small", "", "円"));
    var delta = $("detail-delta");
    delta.textContent = "";
    delta.appendChild(el("span", "detail-delta-label", "前回から"));
    delta.appendChild(deltaNode(product));

    Array.prototype.forEach.call(document.querySelectorAll(".period button"), function (button) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.period) === state.period));
    });

    var stats = $("stats");
    stats.textContent = "";
    [
      ["いま", num(s.current) + "円", shortDate(product.latest.date)],
      ["最安", num(s.min) + "円", shortDate(s.minDate)],
      ["最高", num(s.max) + "円", shortDate(s.maxDate)],
      ["平均", num(s.average) + "円", periodLabel()]
    ].forEach(function (item) {
      var div = el("div");
      div.appendChild(el("dt", "", item[0]));
      var dd = el("dd", "", item[1]);
      dd.appendChild(el("small", "", item[2]));
      div.appendChild(dd);
      stats.appendChild(div);
    });

    // 店舗ごとの価格
    var shopsBody = $("shops");
    shopsBody.textContent = "";
    var entry = state.shops[product.id];
    var shopRows = Logic.shopRows(entry ? entry.shops : []);
    shopRows.forEach(function (row) {
      var tr = el("tr", row.cheapest ? "is-cheapest" : (row.inStock ? "" : "is-out"));
      var shop = el("span", "", row.shop);
      if (row.cheapest) shop.appendChild(el("span", "mark", "最安"));
      var gap = row.gap === null ? "—" : (row.gap === 0 ? "最安" : "+" + num(row.gap) + "円");
      cells(tr, [shop, num(row.price) + "円", gap, row.inStock ? "あり" : "なし"]);
      shopsBody.appendChild(tr);
    });
    if (!shopRows.length) {
      var none = el("tr");
      var cell = el("td", "", product.demo ? "デモで足した商品には、店舗ごとの価格はありません。" : "店舗ごとの価格は、次の取得から記録されます。");
      cell.colSpan = 4;
      none.appendChild(cell);
      shopsBody.appendChild(none);
    }
    $("shops-note").textContent = shopRows.length
      ? shortDate(entry.date) + " の朝に取得。在庫のある店を先に、安い順に、店舗ごとに1件ずつ(最大5店)。在庫切れの店は、差を計算していません。"
      : "";

    // 価格が動いた日
    var days = Logic.changeDays(product.history);
    var daysBody = $("days");
    daysBody.textContent = "";
    (state.allDays ? days : days.slice(0, DAYS_SHOWN)).forEach(function (day) {
      var diff = el("span", day.diff < 0 ? "is-down" : (day.diff > 0 ? "is-up" : ""), signed(day.diff));
      cells(daysBody.appendChild(el("tr")), [day.date, num(day.price) + "円", diff, day.stock || (day.inStock ? "あり" : "なし")]);
    });
    if (!days.length) {
      var flat = el("tr");
      var flatCell = el("td", "", "記録を始めてから、価格も在庫も動いていません。");
      flatCell.colSpan = 4;
      flat.appendChild(flatCell);
      daysBody.appendChild(flat);
    }
    var more = $("days-more");
    more.hidden = state.allDays || days.length <= DAYS_SHOWN;
    more.textContent = "もっと前の日も見る(あと" + Math.max(0, days.length - DAYS_SHOWN) + "日)";

    // 通知の見本
    var line = Logic.notifyLine(product);
    $("notify-sample").textContent = line
      ? "【競合価格チェッカー】" + product.latest.date + " 変動 1件\n" + line
      : "(この商品は前回から変わっていないので、今朝の通知には載りません)";
    $("notify-note").textContent = product.demo
      ? "デモで足した商品です。実際には何も送っていません。"
      : (line ? "今朝の変化で届く内容の見本です。この画面からは送信しません。" : "");

    var link = $("detail-link");
    link.textContent = "";
    link.hidden = !isSafeUrl(product.latest.url);
    if (!link.hidden) {
      var a = el("a", "", "いちばん安い店の商品ページを開く");
      a.href = product.latest.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      link.appendChild(a);
    }

    drawChart(product, records, s);
  }

  function drawChart(product, records, s) {
    destroyChart();
    var canvas = $("chart");
    canvas.setAttribute("aria-label", product.name + " の価格の推移。" + shortDate(records[0].date) + " から " +
      shortDate(records[records.length - 1].date) + " まで。最安 " + num(s.min) + "円、最高 " + num(s.max) + "円、平均 " + num(s.average) + "円。");
    // グラフの部品(外から読む)が届かなかったときは、空の枠ではなく、その事を書く
    canvas.hidden = !window.Chart;
    $("chart-missing").hidden = !!window.Chart;
    if (!window.Chart) return;
    var css = getComputedStyle(document.documentElement);
    var ink = css.getPropertyValue("--ink").trim();
    var muted = css.getPropertyValue("--muted").trim();
    var line = css.getPropertyValue("--line").trim();
    var tag = css.getPropertyValue("--tag").trim();
    var last = records.length - 1;

    state.chart = new Chart(canvas, {
      type: "line",
      data: {
        labels: records.map(function (r) { return shortDate(r.date); }),
        datasets: [{
          label: "価格",
          data: records.map(function (r) { return r.price; }),
          stepped: true,
          borderColor: ink,
          borderWidth: 2,
          pointRadius: records.map(function (r, i) { return !r.inStock || i === last ? 3 : 0; }),
          pointHoverRadius: 5,
          pointHitRadius: 12,
          pointBorderColor: records.map(function (r) { return r.inStock ? ink : muted; }),
          pointBackgroundColor: records.map(function (r) { return r.inStock ? ink : "#fff"; }),
          segment: {
            borderDash: function (ctx) { return records[ctx.p0DataIndex].inStock ? undefined : [4, 4]; },
            borderColor: function (ctx) { return records[ctx.p0DataIndex].inStock ? ink : muted; }
          }
        }, {
          label: "期間内の最安",
          data: records.map(function () { return s.min; }),
          borderColor: tag,
          borderWidth: 1.5,
          borderDash: [6, 4],
          pointRadius: 0,
          pointHitRadius: 0
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            displayColors: false,
            filter: function (item) { return item.datasetIndex === 0; },
            callbacks: {
              title: function (items) { return items.length ? records[items[0].dataIndex].date : ""; },
              label: function (item) {
                var r = records[item.dataIndex];
                return num(r.price) + "円(" + (r.inStock ? "在庫あり" : "在庫切れ") + ")";
              },
              afterLabel: function (item) { return records[item.dataIndex].shop; }
            }
          }
        },
        scales: {
          x: {
            grid: { display: false },
            border: { color: line },
            ticks: { color: muted, maxTicksLimit: 6, maxRotation: 0, font: { size: 12 } }
          },
          y: {
            grace: "12%",
            grid: { color: line },
            border: { display: false },
            ticks: { color: muted, maxTicksLimit: 5, font: { size: 12 }, callback: function (v) { return num(v); } }
          }
        }
      }
    });
  }

  // ---------- まとめと操作 ----------
  function renderSummary() {
    var meta = state.meta;
    var counts = Logic.counts(state.products);
    Object.keys(counts).forEach(function (key) {
      var node = $("count-" + key);
      if (node) node.textContent = String(counts[key]);
    });

    var updated = meta.updated_at ? meta.updated_at.replace("T", " ").slice(0, 16) : "";
    $("updated").textContent = updated ? "最終取得 " + updated + "(毎朝1回更新)" : "";
    $("sample-banner").hidden = meta.mode !== "sample";
    if (meta.failed && meta.failed.length) {
      var banner = $("failure-banner");
      banner.textContent = "前回の取得で " + meta.failed.length + "件の商品を取得できませんでした:" +
        meta.failed.map(function (f) { return f.name; }).join("、");
      banner.hidden = false;
    }
    if (meta.mode === "yahoo") $("credit").innerHTML = YAHOO_CREDIT;
  }

  function bindControls() {
    Array.prototype.forEach.call(document.querySelectorAll(".chip[data-filter]"), function (chip) {
      chip.addEventListener("click", function () { setFilter(chip.dataset.filter); render(); });
    });
    $("search").addEventListener("input", function (event) { state.query = event.target.value; render(); });
    $("sort").addEventListener("change", function (event) { state.sort = event.target.value; render(); });
    Array.prototype.forEach.call(document.querySelectorAll(".period button"), function (button) {
      button.addEventListener("click", function () { state.period = Number(button.dataset.period); render(); });
    });
    $("days-more").addEventListener("click", function () { state.allDays = true; render(); });
    window.matchMedia("(min-width: 62rem)").addEventListener("change", render);
  }

  function setFilter(filter) {
    state.filter = filter;
    Array.prototype.forEach.call(document.querySelectorAll(".chip[data-filter]"), function (chip) {
      chip.setAttribute("aria-pressed", String(chip.dataset.filter === filter));
    });
  }

  function getJson(path) {
    return fetch(path, { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; });
  }

  Promise.all([
    fetch("data/history.csv", { cache: "no-cache" }).then(function (r) {
      if (r.status === 404) return "";
      if (!r.ok) throw new Error("history.csv: " + r.status);
      return r.text();
    }),
    getJson("data/meta.json"),
    getJson("data/shops.json")
  ]).then(function (results) {
    state.meta = results[1] || {};
    state.products = Logic.watchedOnly(Logic.groupByProduct(Logic.toRecords(results[0])), state.meta.watched);
    state.shops = (results[2] && results[2].products) || {};
    if (!state.products.length) {
      $("updated").textContent = "";
      $("no-data").hidden = false;
      return;
    }
    $("workspace").hidden = false;
    renderSummary();
    bindControls();
    render();

    // デモ用:画面の中だけで商品を1つ足す(架空の価格を作る。どこにも通信しない)
    window.PriceApp = {
      products: function () { return state.products; },
      addDemoProduct: function (name) {
        var seed = 0;
        for (var i = 0; i < name.length; i++) seed = (seed * 31 + name.charCodeAt(i)) % 100000;
        var random = function () { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
        var last = state.products[0].latest.date;
        var price = Math.round((1200 + random() * 7000) / 10) * 10;
        var id = "demo-" + Date.now();
        var records = [];
        for (var back = 29; back >= 0; back--) {
          var d = new Date(last + "T00:00:00Z");
          d.setUTCDate(d.getUTCDate() - back);
          if (random() < 0.22) price = Math.max(300, Math.round(price * (1 + (random() - 0.55) * 0.08) / 10) * 10);
          records.push({
            date: d.toISOString().slice(0, 10), id: id, name: name,
            price: price, inStock: random() > 0.06, shop: "", url: ""
          });
        }
        var product = Logic.groupByProduct(records)[0];
        product.demo = true;
        state.products.unshift(product);
        state.query = "";
        $("search").value = "";
        setFilter("all");
        state.selected = product.id;
        state.allDays = false;
        renderSummary();
        render();
        return product;
      }
    };
    document.dispatchEvent(new CustomEvent("app:ready"));
  }).catch(function (error) {
    console.error(error);
    $("updated").textContent = "";
    $("load-error").hidden = false;
  });
})();
