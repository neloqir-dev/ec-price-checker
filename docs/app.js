// 一覧画面:data/history.csv と data/meta.json を読み込んで表示する
(function () {
  "use strict";

  // Yahoo! JAPAN の規定のクレジット表示(改変しないこと)
  var YAHOO_CREDIT =
    "<!-- Begin Yahoo! JAPAN Web Services Attribution Snippet -->\n" +
    '<span style="margin:15px 15px 15px 15px"><a href="https://developer.yahoo.co.jp/sitemap/">Webサービス by Yahoo! JAPAN</a></span>\n' +
    "<!-- End Yahoo! JAPAN Web Services Attribution Snippet -->";

  var state = { products: [], filter: "all", period: 90, charts: [] };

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

  function toRecords(text) {
    var rows = parseCsv(text.replace(/^﻿/, ""));
    var head = rows.shift() || [];
    var col = {};
    head.forEach(function (name, i) { col[name] = i; });
    return rows.map(function (r) {
      return {
        date: r[col["日付"]],
        id: r[col["商品ID"]],
        name: r[col["商品名"]],
        price: Number(r[col["価格"]]),
        inStock: r[col["在庫"]] === "あり",
        shop: r[col["店舗名"]] || "",
        url: r[col["商品URL"]] || ""
      };
    });
  }

  function groupByProduct(records) {
    var map = {};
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

  function yen(n) { return n.toLocaleString("ja-JP"); }
  function shortDate(iso) { var p = iso.split("-"); return Number(p[1]) + "/" + Number(p[2]); }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function isSafeUrl(url) { return /^https:\/\//.test(url); }

  function visibleHistory(product) {
    return state.period ? product.history.slice(-state.period) : product.history;
  }

  function deltaNode(product) {
    if (!product.previous) return el("span", "delta delta-flat", "初回の記録");
    if (product.stockChanged && !product.latest.inStock) return el("span", "delta delta-flat", "前回から在庫切れに");
    if (product.stockChanged && product.diff === 0) return el("span", "delta delta-flat", "前回から入荷");
    if (product.diff === 0) return el("span", "delta delta-flat", "前回から変動なし");
    var up = product.diff > 0;
    var rate = Math.abs(product.diff / product.previous.price * 100).toFixed(1);
    var text = "前回比 " + (up ? "▲" : "▼") + yen(Math.abs(product.diff)) + "円(" + (up ? "+" : "-") + rate + "%)";
    return el("span", "delta " + (up ? "delta-up" : "delta-down"), text);
  }

  function buildCard(product) {
    var view = visibleHistory(product);
    var prices = view.map(function (r) { return r.price; });
    var card = el("article", "card");

    var head = el("div", "card-head");
    if (product.demo) card.classList.add("is-demo");
    head.appendChild(el("h2", "", product.name));
    head.appendChild(el("span", "badge " + (product.latest.inStock ? "badge-in" : "badge-out"),
      product.latest.inStock ? "在庫あり" : "在庫切れ"));
    card.appendChild(head);

    var priceRow = el("div", "price-row");
    var price = el("span", "price", yen(product.latest.price));
    price.appendChild(el("small", "", "円"));
    priceRow.appendChild(price);
    priceRow.appendChild(deltaNode(product));
    card.appendChild(priceRow);

    var facts = el("ul", "facts");
    if (product.latest.shop) facts.appendChild(el("li", "", "店舗 " + product.latest.shop));
    facts.appendChild(el("li", "", "期間内の最安 " + yen(Math.min.apply(null, prices)) + "円"));
    facts.appendChild(el("li", "", "最高 " + yen(Math.max.apply(null, prices)) + "円"));
    card.appendChild(facts);

    var box = el("div", "chart-box");
    var canvas = document.createElement("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", product.name + " の価格推移。" + shortDate(view[0].date) + " から " +
      shortDate(view[view.length - 1].date) + " まで、最安 " + yen(Math.min.apply(null, prices)) + "円、最高 " +
      yen(Math.max.apply(null, prices)) + "円。");
    box.appendChild(canvas);
    card.appendChild(box);

    if (isSafeUrl(product.latest.url)) {
      var link = el("a", "card-link", "店舗の商品ページを開く");
      link.href = product.latest.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      card.appendChild(link);
    }

    return { card: card, canvas: canvas, view: view };
  }

  function drawChart(canvas, view) {
    if (!window.Chart) return null;
    var css = getComputedStyle(document.documentElement);
    var accent = css.getPropertyValue("--accent").trim();
    var muted = css.getPropertyValue("--muted").trim();
    var line = css.getPropertyValue("--line").trim();
    var surface = css.getPropertyValue("--surface").trim();
    var lastIndex = view.length - 1;

    return new Chart(canvas, {
      type: "line",
      data: {
        labels: view.map(function (r) { return shortDate(r.date); }),
        datasets: [{
          data: view.map(function (r) { return r.price; }),
          stepped: true,
          borderColor: accent,
          borderWidth: 2,
          pointRadius: view.map(function (r, i) { return !r.inStock || i === lastIndex ? 3 : 0; }),
          pointHoverRadius: 5,
          pointBorderColor: view.map(function (r) { return r.inStock ? accent : muted; }),
          pointBackgroundColor: view.map(function (r) { return r.inStock ? accent : surface; }),
          segment: {
            borderDash: function (ctx) { return view[ctx.p0DataIndex].inStock ? undefined : [4, 4]; },
            borderColor: function (ctx) { return view[ctx.p0DataIndex].inStock ? accent : muted; }
          }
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
            callbacks: {
              title: function (items) { return view[items[0].dataIndex].date; },
              label: function (item) {
                var r = view[item.dataIndex];
                return yen(r.price) + "円(" + (r.inStock ? "在庫あり" : "在庫切れ") + ")";
              },
              afterLabel: function (item) { return view[item.dataIndex].shop; }
            }
          }
        },
        scales: {
          x: {
            grid: { display: false },
            border: { color: line },
            ticks: { color: muted, maxTicksLimit: 6, maxRotation: 0, font: { size: 11 } }
          },
          y: {
            grace: "10%",
            grid: { color: line },
            border: { display: false },
            ticks: {
              color: muted,
              maxTicksLimit: 5,
              font: { size: 11 },
              callback: function (v) { return yen(v) + "円"; }
            }
          }
        }
      }
    });
  }

  function matchesFilter(product) {
    if (state.filter === "changed") return product.diff !== 0 || product.stockChanged;
    if (state.filter === "out") return !product.latest.inStock;
    return true;
  }

  function render() {
    state.charts.forEach(function (c) { if (c) c.destroy(); });
    state.charts = [];
    var container = document.getElementById("cards");
    container.textContent = "";
    var shown = state.products.filter(matchesFilter);
    shown.forEach(function (product) {
      var built = buildCard(product);
      container.appendChild(built.card);
      state.charts.push(drawChart(built.canvas, built.view));
    });
    document.getElementById("empty").hidden = shown.length > 0;
  }

  function setTile(id, count) {
    var node = document.getElementById(id);
    node.textContent = String(count);
    node.appendChild(el("small", "", "件"));
  }

  function renderSummary(meta) {
    setTile("tile-total", state.products.length);
    setTile("tile-changed", state.products.filter(function (p) { return p.diff !== 0 || p.stockChanged; }).length);
    setTile("tile-out", state.products.filter(function (p) { return !p.latest.inStock; }).length);

    var updated = meta.updated_at ? meta.updated_at.replace("T", " ").slice(0, 16) : "";
    document.getElementById("updated").textContent = updated ? "最終取得 " + updated + "(毎朝1回更新)" : "";

    document.getElementById("sample-banner").hidden = meta.mode !== "sample";
    if (meta.failed && meta.failed.length) {
      var banner = document.getElementById("failure-banner");
      banner.textContent = "前回の取得で " + meta.failed.length + "件の商品を取得できませんでした:" +
        meta.failed.map(function (f) { return f.name; }).join("、");
      banner.hidden = false;
    }
    if (meta.mode === "yahoo") {
      document.getElementById("credit").innerHTML = YAHOO_CREDIT;
    }
  }

  function bindControls() {
    document.querySelectorAll(".chip[data-filter]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        state.filter = chip.dataset.filter;
        document.querySelectorAll(".chip[data-filter]").forEach(function (other) {
          other.setAttribute("aria-pressed", String(other === chip));
        });
        render();
      });
    });
    document.getElementById("period").addEventListener("change", function (event) {
      state.period = Number(event.target.value);
      render();
    });
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
  }

  Promise.all([
    fetch("data/history.csv", { cache: "no-cache" }).then(function (r) {
      if (r.status === 404) return "";
      if (!r.ok) throw new Error("history.csv: " + r.status);
      return r.text();
    }),
    fetch("data/meta.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : {}; })
  ]).then(function (results) {
    // 前回から動きのあった商品を先頭に並べる
    var moved = function (p) { return p.diff !== 0 || p.stockChanged ? 0 : 1; };
    state.products = groupByProduct(toRecords(results[0])).sort(function (a, b) {
      return moved(a) - moved(b);
    });
    if (!state.products.length) {
      document.getElementById("updated").textContent = "";
      document.getElementById("no-data").hidden = false;
      document.querySelectorAll(".tiles, .controls, .legend").forEach(function (node) { node.hidden = true; });
      return;
    }
    renderSummary(results[1]);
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
        var records = [];
        for (var back = 29; back >= 0; back--) {
          var d = new Date(last + "T00:00:00Z");
          d.setUTCDate(d.getUTCDate() - back);
          if (random() < 0.22) price = Math.max(300, Math.round(price * (1 + (random() - 0.55) * 0.08) / 10) * 10);
          records.push({
            date: d.toISOString().slice(0, 10), id: "demo-" + Date.now(), name: name,
            price: price, inStock: random() > 0.06, shop: "デモ用の架空データ", url: ""
          });
        }
        var product = groupByProduct(records)[0];
        product.demo = true;
        state.products.unshift(product);
        state.filter = "all";
        document.querySelectorAll(".chip[data-filter]").forEach(function (chip) {
          chip.setAttribute("aria-pressed", String(chip.dataset.filter === "all"));
        });
        renderSummary(results[1]);
        render();
        return product;
      }
    };
    document.dispatchEvent(new CustomEvent("app:ready"));
  }).catch(function (error) {
    console.error(error);
    document.getElementById("updated").textContent = "";
    document.getElementById("load-error").hidden = false;
  });
})();
