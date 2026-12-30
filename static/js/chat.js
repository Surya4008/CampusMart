// Live chat page: sends without a reload and polls for new messages.
// Without JavaScript the form still works as a normal POST.
(function () {
  "use strict";
  var log = document.getElementById("chat-log");
  var form = document.getElementById("chat-form");
  if (!log || !form || !window.fetch) return;
  var box = form.elements.text;
  var errorBox = document.getElementById("chat-error");
  var lastId = Number(log.dataset.lastId);
  var busy = false, again = false, sending = false;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text; // textContent: never inject HTML
    return node;
  }

  function show(m) {
    var empty = document.getElementById("chat-empty");
    if (empty) empty.remove();
    var bubble = el("div", "cm-bubble" + (m.mine ? " cm-bubble-mine" : ""));
    if (m.product) {
      var link = el("a", "cm-bubble-product", m.product);
      link.href = m.product_url;
      link.prepend(el("i", "bi bi-tag me-1"));
      bubble.appendChild(link);
    }
    bubble.appendChild(el("div", "cm-bubble-text", m.text));
    bubble.appendChild(el("div", "cm-bubble-time", m.time));
    log.appendChild(bubble);
  }

  function poll() {
    if (busy) { again = true; return; }
    busy = true;
    fetch(log.dataset.updatesUrl + "?after=" + lastId, { credentials: "same-origin" })
      .then(function (r) {
        if (!r.ok || r.redirected) throw new Error("unavailable");
        return r.json();
      })
      .then(function (data) {
        if (!data.messages.length) return;
        var atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
        var mine = false;
        data.messages.forEach(function (m) {
          show(m);
          lastId = m.id;
          mine = mine || m.mine;
        });
        // They are read now: let chat-notify.js refresh the badge at once.
        document.dispatchEvent(new Event("cm-chat-read"));
        if (atBottom || mine) log.scrollTop = log.scrollHeight;
      })
      .catch(function () {}) // try again on the next tick
      .finally(function () {
        busy = false;
        if (again) { again = false; poll(); }
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (sending || !box.value.trim()) return;
    sending = true;
    errorBox.textContent = "";
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin"
    })
      .then(function (r) {
        if (r.redirected) throw new Error("logged out");
        return r.json();
      })
      .then(function (data) {
        if (!data.ok) { errorBox.textContent = data.error; return; }
        box.value = "";
        var product = document.getElementById("chat-product");
        if (product) product.remove();
        poll();
      })
      .catch(function () {
        errorBox.textContent = "Not sent. Check your connection, or reload the page and log in again.";
      })
      .finally(function () { sending = false; box.focus(); });
  });

  // Enter sends, Shift+Enter starts a new line.
  box.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  log.scrollTop = log.scrollHeight;
  setInterval(function () { if (!document.hidden) poll(); }, 3000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
})();
