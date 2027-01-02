// One open conversation: shows messages, polls for new ones and sends replies.
// Shared by the full page (chat-page.js) and the panel (chat-panel.js).
window.CampusChat = (function () {
  "use strict";

  // Runs fn every `ms`, but never while the tab is hidden; catches up on return.
  function every(ms, fn) {
    function tick() { if (!document.hidden) fn(); }
    var timer = setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    return function stop() {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }

  function getJson(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error("unavailable");
      return r.json();
    });
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text; // textContent: never inject HTML
    return node;
  }

  function bubble(m) {
    var node = el("div", "cm-bubble" + (m.mine ? " cm-bubble-mine" : ""));
    if (m.product) {
      var link = el("a", "cm-bubble-product", m.product);
      link.href = m.product_url;
      link.prepend(el("i", "bi bi-tag me-1"));
      node.appendChild(link);
    }
    node.appendChild(el("div", "cm-bubble-text", m.text));
    node.appendChild(el("div", "cm-bubble-time", m.time));
    return node;
  }

  // root holds the markup of chat/_thread_body.html; url is the thread's address.
  function openThread(root, url, options) {
    var log = root.querySelector("#chat-log");
    var form = root.querySelector("#chat-form"); // absent until verified
    var productBox = root.querySelector("#chat-product");
    var lastId = Number(log.dataset.lastId);
    var known = new Set(); // own messages already shown after sending
    var busy = false, sending = 0, closed = false;
    options = options || {};

    function append(node) {
      var empty = log.querySelector("#chat-empty");
      if (empty) empty.remove();
      log.appendChild(node);
    }

    function toBottom() { log.scrollTop = log.scrollHeight; }

    function reportRead() {
      var token = document.querySelector("[name=csrfmiddlewaretoken]");
      var body = new FormData();
      body.append("up_to", lastId);
      body.append("csrfmiddlewaretoken", token ? token.value : "");
      fetch(url + "read/", { method: "POST", body: body, credentials: "same-origin" })
        .then(function () { document.dispatchEvent(new Event("cm-chat-read")); })
        .catch(function () {}); // reported again with the next message
    }

    function poll() {
      if (busy || sending || closed) return;
      busy = true;
      var first = !lastId;
      var query = first ? (options.product ? "?product=" + options.product : "") : "?after=" + lastId;
      getJson(url + "updates/" + query)
        .then(function (data) {
          // A reply being sent could be in this answer too; ask again afterwards.
          if (closed || sending) return;
          if (options.onLoad) { options.onLoad(data); options.onLoad = null; }
          if (!data.messages.length) return;
          var atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
          var received = false;
          data.messages.forEach(function (m) {
            lastId = m.id;
            if (known.has(m.id)) return;
            append(bubble(m));
            received = received || !m.mine;
          });
          if (received) reportRead();
          if (atBottom || first) toBottom();
        })
        .catch(function () { if (options.onError && options.onLoad) options.onError(); })
        .finally(function () { busy = false; });
    }

    function send(body, node) {
      var status = node.querySelector(".cm-bubble-time");
      node.classList.remove("cm-bubble-failed");
      status.textContent = "Sending…";
      sending += 1;
      fetch(url, {
        method: "POST", body: body, credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest" }
      })
        .then(function (r) {
          if (r.redirected) throw new Error("You are logged out. Log in again.");
          return r.json().catch(function () { throw new Error("Not sent."); });
        })
        .then(function (data) {
          if (!data.ok) throw new Error(data.error);
          known.add(data.message.id);
          node.replaceWith(bubble(data.message));
        })
        .catch(function (error) {
          node.classList.add("cm-bubble-failed");
          // fetch() itself fails with a TypeError when there is no connection.
          status.textContent = (error instanceof TypeError ? "Not sent. Check your connection." : error.message) + " ";
          var retry = el("button", "btn btn-link btn-sm p-0", "Try again");
          retry.type = "button";
          retry.addEventListener("click", function () { send(body, node); });
          status.appendChild(retry);
        })
        .finally(function () {
          sending -= 1;
          toBottom();
          poll();
        });
    }

    if (form) {
      var box = form.elements.text;
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var text = box.value.trim();
        if (!text) return;
        var body = new FormData(form);
        var asking = productBox && !productBox.hidden;
        if (!asking) body.delete("product");
        var node = bubble({ mine: true, text: text, time: "" });
        append(node);
        toBottom();
        box.value = "";
        if (asking) productBox.hidden = true;
        send(body, node);
        box.focus();
      });
      // Enter sends, Shift+Enter starts a new line.
      box.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          form.requestSubmit();
        }
      });
    }

    toBottom();
    var stopPolling = every(3000, poll);
    return {
      poll: poll,
      close: function () { closed = true; stopPolling(); }
    };
  }

  return { every: every, getJson: getJson, el: el, openThread: openThread, panelOpen: false };
})();
