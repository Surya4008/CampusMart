// Share buttons: the phone's own share sheet, or a small menu. Without this
// file they are WhatsApp links.
(function () {
  "use strict";
  var menu = document.getElementById("share-menu");
  if (!menu || !menu.showModal) return;
  var touch = window.matchMedia("(pointer: coarse)");
  var copy = menu.querySelector("[data-copy]");
  var current;

  document.querySelectorAll("[data-share]").forEach(function (link) {
    link.setAttribute("role", "button");
    link.setAttribute("aria-haspopup", "dialog");
  });

  function open(link) {
    menu.querySelector("[data-whatsapp]").href = link.href;
    menu.querySelector("[data-telegram]").href = link.dataset.telegram;
    menu.showModal(); // keeps the focus inside, closes on Esc and returns the focus
    place();
  }
  function place() {
    var at = current.getBoundingClientRect();
    var left = Math.min(at.left, window.innerWidth - menu.offsetWidth - 8);
    var below = at.bottom + 4;
    var fits = below + menu.offsetHeight < window.innerHeight;
    menu.style.left = Math.max(8, left) + "px";
    menu.style.top = Math.max(8, fits ? below : at.top - menu.offsetHeight - 4) + "px";
  }

  function write(text) {
    if (navigator.clipboard) return navigator.clipboard.writeText(text);
    return Promise.reject(new Error("no clipboard"));
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest("[data-share]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    current = link;
    if (!touch.matches || !navigator.share) { open(link); return; }
    navigator.share({ title: link.dataset.title, text: link.dataset.text, url: link.dataset.url })
      .catch(function (error) { if (error.name !== "AbortError") open(link); });
  });
  document.addEventListener("keydown", function (event) { // links ignore the space bar
    if (event.key === " " && event.target.matches("[data-share]")) {
      event.preventDefault();
      event.target.click();
    }
  });

  copy.addEventListener("click", function () {
    menu.close();
    write(current.dataset.url)
      .then(function () { CampusMart.toast("Link copied", "success"); })
      .catch(function () { window.prompt("Copy this link:", current.dataset.url); });
  });
  menu.addEventListener("click", function (event) {
    // The dialog itself is only hit outside the items, i.e. on the backdrop.
    if (event.target === menu || event.target.closest("a")) menu.close();
  });
  window.addEventListener("scroll", function () { if (menu.open) place(); }, { passive: true });
})();
