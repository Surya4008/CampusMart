// CampusMart front-end helpers: toasts, add-to-cart without a page reload,
// loading states and the navbar shadow. Everything still works without
// JavaScript (normal POST + redirect).
(function () {
  "use strict";

  var TOAST_MS = 4000;

  // Bootstrap pauses the countdown while the toast is hovered or focused.
  function startToast(node) {
    node.addEventListener("hidden.bs.toast", function () { node.remove(); });
    new bootstrap.Toast(node, { delay: TOAST_MS }).show();
  }

  // content: text, or a DOM node. level: success, info, warning or danger.
  function toast(content, level) {
    var template = document.getElementById("toast-template");
    var node = template.content.firstElementChild.cloneNode(true);
    node.classList.remove("show", "cm-toast-");
    node.classList.add("cm-toast-" + level);
    node.querySelector(".toast-body").append(content); // text is never parsed as HTML
    document.getElementById("messages").prepend(node);
    startToast(node);
  }
  window.CampusMart = { toast: toast };

  document.querySelectorAll("#messages .toast").forEach(startToast);

  function updateBadges(count) {
    document.querySelectorAll(".cart-badge").forEach(function (badge) {
      badge.textContent = count;
      badge.classList.toggle("d-none", !count);
    });
  }

  // --- Submit buttons: spinner, and no second submit ------------------------
  function setBusy(form, busy) {
    form.dataset.busy = busy ? "1" : "";
    form.querySelectorAll("button[type=submit]").forEach(function (button) {
      button.disabled = busy;
      var spinner = button.querySelector(".cm-spinner");
      if (busy && !spinner) {
        spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm cm-spinner";
        spinner.setAttribute("aria-hidden", "true");
        button.prepend(spinner);
      } else if (!busy && spinner) spinner.remove();
    });
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.dataset.busy) { event.preventDefault(); return; }
    if (event.defaultPrevented) return; // handled elsewhere, e.g. chat
    if (!form.classList.contains("js-add-to-cart") || !window.fetch) {
      // After this event, or the browser would leave out the pressed button.
      setTimeout(function () { setBusy(form, true); });
      return;
    }
    event.preventDefault();
    var body = new FormData(form);
    setBusy(form, true);
    fetch(form.action, {
      method: "POST",
      body: body,
      headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
      credentials: "same-origin"
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        updateBadges(data.cart_count);
        toast(data.message, data.ok ? "success" : "warning");
      })
      .catch(function () { form.submit(); })
      .finally(function () { setBusy(form, false); });
  });
  // Coming back with the browser's Back button restores the page as it was left.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    document.querySelectorAll("form[data-busy='1']").forEach(function (form) { setBusy(form, false); });
  });

  // --- Product photos: a shimmering placeholder until each one arrives --------
  document.querySelectorAll(".cm-photo img").forEach(function (img) {
    if (img.complete) return;
    var frame = img.closest(".cm-photo");
    frame.classList.add("cm-skeleton");
    ["load", "error"].forEach(function (name) {
      img.addEventListener(name, function () { frame.classList.remove("cm-skeleton"); });
    });
  });

  // --- The navbar lifts off the page once it scrolls -------------------------
  var navbar = document.querySelector(".cm-navbar");
  function lift() { navbar.classList.toggle("cm-scrolled", window.scrollY > 4); }
  if (navbar) { window.addEventListener("scroll", lift, { passive: true }); lift(); }
})();
