// While logged in: keeps the unread badge current and shows a toast when a new
// message arrives. Pauses while the chat panel is open, which has its own updates.
(function () {
  "use strict";
  var url = document.body.dataset.chatUnreadUrl;
  if (!url || !window.fetch) return;
  var title = document.title;
  var fab = document.getElementById("chat-fab");
  var KEY = "cm-chat-notified";

  function seen() { try { return Number(sessionStorage.getItem(KEY)) || 0; } catch (e) { return 0; } }
  function remember(id) { try { sessionStorage.setItem(KEY, id); } catch (e) { /* private mode */ } }

  function announce(latest) {
    var link = CampusChat.el("a", "fw-semibold", "New message from " + latest.sender);
    link.href = latest.url;
    link.dataset.chatUser = latest.user_id; // opens in the panel
    CampusMart.toast(link, "info");
  }

  function check() {
    CampusChat.getJson(url).then(function (data) {
      document.querySelectorAll(".chat-badge").forEach(function (badge) {
        badge.textContent = data.count > 99 ? "99+" : data.count;
        badge.classList.toggle("d-none", !data.count);
      });
      if (fab) fab.setAttribute("aria-label", data.count ? "Messages, " + data.count + " unread" : "Messages");
      document.title = (data.count ? "(" + data.count + ") " : "") + title;
      if (data.latest && data.latest.id > seen()) {
        remember(data.latest.id);
        // An open conversation already shows its own messages.
        if (!CampusChat.panelOpen && new URL(data.latest.url, location.href).pathname !== location.pathname) announce(data.latest);
      }
    }).catch(function () {}); // try again on the next tick
  }

  document.addEventListener("cm-chat-read", check);
  check();
  CampusChat.every(8000, function () { if (!CampusChat.panelOpen) check(); });
})();
