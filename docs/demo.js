// 画面の演出とデモ:上を流れる価格の帯と、「商品を足してみる」の再現。
// デモで足した商品は架空の価格で、ページを閉じると消える。どこにも通信しない。
(function () {
  "use strict";

  var STEP_MS = 650;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function yen(n) { return n.toLocaleString("ja-JP"); }

  function buildTicker() {
    var track = document.getElementById("ticker-track");
    track.textContent = "";
    var products = window.PriceApp.products();
    // 途切れずに流れ続けるよう、同じ並びを2回入れる
    for (var round = 0; round < 2; round++) {
      products.forEach(function (product) {
        var item = el("span", "ticker-item", product.name.replace("【サンプル】", ""));
        item.appendChild(el("b", "", yen(product.latest.price) + "円"));
        if (!product.latest.inStock) item.appendChild(el("span", "flat", "在庫切れ"));
        else if (product.diff > 0) item.appendChild(el("span", "up", "▲" + yen(product.diff)));
        else if (product.diff < 0) item.appendChild(el("span", "down", "▼" + yen(-product.diff)));
        else item.appendChild(el("span", "flat", "―"));
        track.appendChild(item);
      });
    }
  }

  // 入力がURLなら、それらしい商品名に直す(実際のページは見に行かない)
  function nameFrom(input) {
    var text = input.trim();
    if (!/^https?:\/\//i.test(text)) return text.slice(0, 40);
    try {
      var url = new URL(text);
      var last = decodeURIComponent(url.pathname.split("/").filter(Boolean).pop() || "").replace(/\.[a-z0-9]+$/i, "");
      return (url.hostname.replace(/^www\./, "") + " の商品" + (last ? "(" + last.slice(0, 20) + ")" : "")).slice(0, 48);
    } catch (error) {
      return text.slice(0, 40);
    }
  }

  function runSteps(done) {
    var list = document.getElementById("adder-steps");
    var items = list.querySelectorAll("li");
    list.hidden = false;
    items.forEach(function (item) { item.className = ""; });
    var index = 0;
    (function next() {
      if (index > 0) items[index - 1].className = "is-done";
      if (index === items.length) { done(); return; }
      items[index].className = "is-active";
      index += 1;
      setTimeout(next, STEP_MS);
    })();
  }

  document.addEventListener("app:ready", function () {
    buildTicker();
    document.getElementById("adder").hidden = false;

    var form = document.getElementById("adder-form");
    var input = document.getElementById("adder-input");
    var button = form.querySelector("button");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var name = nameFrom(input.value);
      if (!name) { input.focus(); return; }
      button.disabled = true;
      runSteps(function () {
        window.PriceApp.addDemoProduct(name);
        buildTicker();
        var row = document.querySelector("#rows .row.is-selected");
        if (row) {
          row.classList.add("is-new");
          row.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        input.value = "";
        button.disabled = false;
      });
    });
  });
})();
