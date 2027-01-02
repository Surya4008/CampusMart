// The Categories menu. With a mouse it opens on hover; with touch, a click or the
// keyboard it opens from its button. In the collapsed navbar it is an accordion.
(function () {
  "use strict";
  var OPEN_MS = 150, CLOSE_MS = 300, SWITCH_MS = 100;
  var root = document.querySelector("[data-category-menu]");
  if (!root) return;
  var button = root.querySelector(".dropdown-toggle");
  var menu = document.getElementById("category-menu");
  var items = Array.from(menu.querySelectorAll(".cm-cat-item"));
  var wide = window.matchMedia("(min-width: 1200px)"); // .navbar-expand-xl
  var timer, switchTimer, byHover = false;

  function isOpen() { return menu.classList.contains("show"); }
  function toggleItem(item, open) {
    var more = item.querySelector(".cm-cat-more");
    if (!more) return;
    more.setAttribute("aria-expanded", String(open));
    item.classList.toggle("open", open);
  }
  function openOnly(item) {
    items.forEach(function (other) { toggleItem(other, other === item); });
  }
  function setOpen(open) {
    clearTimeout(timer);
    clearTimeout(switchTimer);
    menu.classList.toggle("show", open);
    button.setAttribute("aria-expanded", String(open));
    byHover = false;
    if (!open) openOnly(null);
  }

  // --- Mouse -----------------------------------------------------------------
  function hovers(event) { return event.pointerType === "mouse" && wide.matches; }
  root.addEventListener("pointerenter", function (event) {
    if (!hovers(event)) return;
    clearTimeout(timer);
    if (!isOpen()) timer = setTimeout(function () { setOpen(true); byHover = true; }, OPEN_MS);
  });
  root.addEventListener("pointerleave", function (event) {
    if (!hovers(event)) return;
    clearTimeout(timer);
    timer = setTimeout(function () { setOpen(false); }, CLOSE_MS);
  });
  items.forEach(function (item) {
    // A short wait, so crossing a neighbour on the way to the panel is harmless.
    item.addEventListener("pointerenter", function (event) {
      if (!hovers(event)) return;
      clearTimeout(switchTimer);
      switchTimer = setTimeout(function () { openOnly(item); }, SWITCH_MS);
    });
  });

  // --- Click and tap -----------------------------------------------------------
  button.addEventListener("click", function (event) {
    // A click just after hovering keeps the menu that the hover opened.
    if (isOpen() && byHover) { byHover = false; return; }
    setOpen(!isOpen());
    if (isOpen() && event.detail === 0) focusOn(links(menu)[0]); // Enter or Space
  });
  menu.addEventListener("click", function (event) {
    var more = event.target.closest(".cm-cat-more");
    if (!more) return;
    var item = more.parentElement;
    clearTimeout(switchTimer);
    openOnly(item.classList.contains("open") ? null : item);
  });
  document.addEventListener("click", function (event) {
    if (isOpen() && !root.contains(event.target)) setOpen(false);
  });
  root.addEventListener("focusout", function (event) {
    if (event.relatedTarget && !root.contains(event.relatedTarget)) setOpen(false);
  });

  // --- Keyboard ------------------------------------------------------------------
  function links(list) {
    return Array.from(list.children).map(function (li) { return li.querySelector("a"); }).filter(Boolean);
  }
  function focusOn(node) { if (node) node.focus(); }

  root.addEventListener("keydown", function (event) {
    var key = event.key;
    if (key === "Escape") {
      if (!isOpen()) return;
      event.preventDefault();
      setOpen(false);
      button.focus();
      return;
    }
    if (document.activeElement === button) {
      if (key !== "ArrowDown") return;
      event.preventDefault();
      if (!isOpen()) setOpen(true);
      byHover = false;
      focusOn(links(menu)[0]);
      return;
    }
    var list = document.activeElement.closest(".cm-cat-sub") || menu;
    var all = links(list);
    var item = document.activeElement.closest(".cm-cat-item");
    var at = all.indexOf(document.activeElement.closest("li").querySelector("a"));
    var target;
    if (key === "ArrowDown") target = all[(at + 1) % all.length];
    else if (key === "ArrowUp") target = all[(at - 1 + all.length) % all.length];
    else if (key === "Home") target = all[0];
    else if (key === "End") target = all[all.length - 1];
    else if (key === "ArrowRight" && list === menu && item.querySelector(".cm-cat-sub")) {
      openOnly(item);
      target = links(item.querySelector(".cm-cat-sub"))[0];
    } else if (key === "ArrowLeft" && list !== menu) {
      openOnly(null);
      target = item.querySelector("a");
    } else return;
    event.preventDefault();
    focusOn(target);
  });

  // Closing the phone navbar, or turning the screen, starts from a closed menu.
  document.getElementById("mainNav").addEventListener("hidden.bs.collapse", function (event) {
    if (event.target.id === "mainNav") setOpen(false);
  });
  wide.addEventListener("change", function () { setOpen(false); });
})();
