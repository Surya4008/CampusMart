// On every page while logged in: keeps the unread badge current and shows a
// popup when a new message arrives.
(function () {
  "use strict";
  var link = document.querySelector("[data-chat-unread-url]");
  if (!link || !window.fetch) return;
  var title = document.title;
  var KEY = "cm-chat-notified";
  var timer;

  function seen() { try { return Number(sessionStorage.getItem(KEY)) || 0; } catch (e) { return 0; } }
  function remember(id) { try { sessionStorage.setItem(KEY, id); } catch (e) { /* private mode */ } }

  function popup(latest) {
    var box = document.getElementById("messages");
    if (!box) return;
    var div = document.createElement("div");
    div.className = "alert alert-info fade show";
    var a = document.createElement("a");
    a.className = "alert-link";
    a.href = latest.url;
    a.textContent = "New message from " + latest.sender; // never inject HTML
    div.appendChild(a);
    box.prepend(div);
    setTimeout(function () { div.remove(); }, 5000);
  }

  function check() {
    fetch(link.dataset.chatUnreadUrl, { credentials: "same-origin" })
      .then(function (r) {
        if (r.redirected) { clearInterval(timer); throw new Error("logged out"); }
        if (!r.ok) throw new Error("unavailable");
        return r.json();
      })
      .then(function (data) {
        document.querySelectorAll(".chat-badge").forEach(function (badge) {
          badge.textContent = data.count;
          badge.classList.toggle("d-none", !data.count);
        });
        document.title = (data.count ? "(" + data.count + ") " : "") + title;
        if (data.latest && data.latest.id > seen()) {
          remember(data.latest.id);
          // The open chat already shows its own messages.
          if (new URL(data.latest.url, location.href).pathname !== location.pathname) popup(data.latest);
        }
      })
      .catch(function () {});
  }

  document.addEventListener("cm-chat-read", check);
  check();
  timer = setInterval(check, 8000);
})();
