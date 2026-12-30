// CampusMart front-end helpers: add-to-cart without a page reload and a live
// cart badge. Forms keep working without JavaScript (normal POST + redirect).
(function () {
  "use strict";

  function updateBadges(count) {
    document.querySelectorAll(".cart-badge").forEach(function (badge) {
      badge.textContent = count;
      badge.classList.toggle("d-none", !count);
    });
  }

  function flash(message, ok) {
    var box = document.getElementById("messages");
    if (!box) return;
    var div = document.createElement("div");
    div.className = "alert alert-" + (ok ? "success" : "warning") + " alert-dismissible fade show";
    div.setAttribute("role", "alert");
    div.textContent = message; // textContent: never inject HTML
    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn-close";
    close.setAttribute("data-bs-dismiss", "alert");
    close.setAttribute("aria-label", "Close");
    div.appendChild(close);
    box.prepend(div);
    setTimeout(function () { div.classList.remove("show"); div.remove(); }, ok ? 2500 : 5000);
  }

  // Success and info popups close after 2.5 seconds (5 if the text is long);
  // errors stay until dismissed.
  document.querySelectorAll("#messages .alert-success, #messages .alert-info").forEach(function (alert) {
    setTimeout(function () {
      if (alert.isConnected) bootstrap.Alert.getOrCreateInstance(alert).close();
    }, alert.textContent.trim().length > 80 ? 5000 : 2500);
  });

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.classList || !form.classList.contains("js-add-to-cart")) return;
    if (!window.fetch) return;
    event.preventDefault();
    var button = form.querySelector("button[type=submit]");
    if (button) button.disabled = true;
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
      credentials: "same-origin"
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        updateBadges(data.cart_count);
        flash(data.message, data.ok);
      })
      .catch(function () { form.submit(); })
      .finally(function () { if (button) button.disabled = false; });
  });
})();
