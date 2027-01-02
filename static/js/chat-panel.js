// The floating chat button: opens the conversation list, or one conversation,
// in a panel. Links with data-chat-user="<id>" open straight on that person.
(function () {
  "use strict";
  var fab = document.getElementById("chat-fab");
  var panel = document.getElementById("chat-panel");
  if (!fab || !panel || !window.fetch) return;

  var view = panel.querySelector("[data-chat-view]");
  var heading = document.getElementById("chat-panel-title");
  var back = panel.querySelector("[data-chat-back]");
  var template = document.getElementById("chat-thread-template");
  var viewer = panel.dataset.user; // empty when logged out
  var phone = window.matchMedia("(max-width: 575.98px)");
  var el = CampusChat.el;
  var thread = null, stopList = null, returnTo = fab;

  // --- Remember what was open, per account, until the tab closes -----------
  var KEY = "cm-chat-panel";
  function remember(state) {
    try {
      if (state) sessionStorage.setItem(KEY, JSON.stringify(Object.assign({ viewer: viewer }, state)));
      else sessionStorage.removeItem(KEY);
    } catch (e) { /* private mode */ }
  }
  function remembered() {
    try {
      var state = JSON.parse(sessionStorage.getItem(KEY));
      return state && viewer && state.viewer === viewer ? state : null;
    } catch (e) { return null; }
  }

  // --- Views ---------------------------------------------------------------
  function leave() {
    if (thread) thread.close();
    if (stopList) stopList();
    thread = stopList = null;
  }

  function placeholders(count) {
    var box = el("div", "p-3");
    box.setAttribute("aria-hidden", "true");
    for (var i = 0; i < count; i++) box.appendChild(el("div", "cm-skeleton cm-skeleton-row"));
    return box;
  }

  function problem(retry) {
    var box = el("div", "cm-chat-guest");
    box.appendChild(el("p", "", "Couldn't load your messages."));
    var button = el("button", "btn btn-outline-primary", "Try again");
    button.type = "button";
    button.addEventListener("click", retry);
    box.appendChild(button);
    view.replaceChildren(box);
  }

  function row(c) {
    var item = el("button", "cm-chat-row" + (c.unread ? " cm-chat-row-unread" : ""));
    item.type = "button";
    item.dataset.user = c.user_id;
    var photo = el(c.photo ? "img" : "span", "cm-chat-photo");
    if (c.photo) { photo.src = c.photo; photo.alt = ""; } else photo.appendChild(el("i", "bi bi-person"));
    var text = el("span", "cm-chat-row-text");
    text.appendChild(el("span", "cm-chat-row-name", c.name));
    if (c.product) text.appendChild(el("span", "cm-chat-row-product", c.product));
    text.appendChild(el("span", "cm-chat-row-last", (c.mine ? "You: " : "") + c.last));
    var side = el("span", "cm-chat-row-side");
    side.appendChild(el("span", "", c.time));
    if (c.unread) {
      side.appendChild(el("span", "cm-chat-dot"));
      side.appendChild(el("span", "visually-hidden", c.unread + " unread"));
    }
    item.append(photo, text, side);
    item.addEventListener("click", function () { showThread(c.user_id, c.name); });
    return item;
  }

  function showList() {
    leave();
    back.hidden = true;
    heading.textContent = "Messages";
    remember({ open: true });
    view.replaceChildren(placeholders(4));
    var active = true, loaded = "";
    function load() {
      CampusChat.getJson(panel.dataset.conversationsUrl).then(function (data) {
        var now = JSON.stringify(data.conversations);
        if (!active || now === loaded) return; // redraw only on a change
        loaded = now;
        var focused = view.contains(document.activeElement) && document.activeElement.dataset.user;
        if (!data.conversations.length) {
          var empty = el("div", "cm-chat-guest");
          empty.appendChild(el("p", "", "No messages yet. Open a student's product and choose “Chat with seller” to start."));
          view.replaceChildren(empty);
          return;
        }
        var list = el("div", "cm-chat-list");
        list.append.apply(list, data.conversations.map(row));
        view.replaceChildren(list);
        var same = focused && list.querySelector('[data-user="' + focused + '"]');
        if (same) same.focus();
      }).catch(function () { if (active && !loaded) problem(showList); });
    }
    var stop = CampusChat.every(8000, load);
    stopList = function () { active = false; stop(); };
    load();
  }

  function showThread(userId, name, product) {
    leave();
    back.hidden = false;
    heading.textContent = name || "Messages";
    remember({ open: true, user: userId, name: name, product: product });
    var body = el("div", "cm-chat-thread");
    body.appendChild(template.content.cloneNode(true));
    var log = body.querySelector("#chat-log");
    var empty = body.querySelector("#chat-empty");
    empty.hidden = true;
    var loading = placeholders(3);
    log.prepend(loading);
    log.setAttribute("aria-busy", "true"); // don't read out the whole history
    view.replaceChildren(body);
    thread = CampusChat.openThread(body, panel.dataset.threadUrl.replace("/0/", "/" + userId + "/"), {
      product: product,
      onLoad: function (data) {
        loading.remove();
        empty.hidden = false;
        heading.textContent = data.name;
        remember({ open: true, user: userId, name: data.name });
        var box = body.querySelector("#chat-product");
        if (box && data.product) {
          box.querySelector("strong").textContent = data.product.name;
          box.querySelector("input").value = data.product.id;
          box.hidden = false;
        }
        setTimeout(function () { log.removeAttribute("aria-busy"); }, 500);
      },
      onError: function () { problem(function () { showThread(userId, name, product); }); }
    });
    thread.poll();
    focusInside();
  }

  // --- Opening, closing and focus -------------------------------------------
  function focusInside() {
    var box = view.querySelector("textarea");
    // On a phone, focusing the box would pop up the keyboard straight away.
    (box && !phone.matches ? box : heading).focus();
  }

  function open(userId, product, from) {
    returnTo = from || fab;
    panel.hidden = false;
    CampusChat.panelOpen = true;
    fab.setAttribute("aria-expanded", "true");
    document.documentElement.classList.add("cm-chat-open");
    if (viewer) {
      if (userId) showThread(userId, "", product); else showList();
    }
    focusInside();
  }

  function close() {
    var state = remembered();
    leave();
    panel.hidden = true;
    CampusChat.panelOpen = false;
    fab.setAttribute("aria-expanded", "false");
    document.documentElement.classList.remove("cm-chat-open");
    if (state) remember(Object.assign(state, { open: false }));
    (returnTo.isConnected ? returnTo : fab).focus();
    document.dispatchEvent(new Event("cm-chat-read")); // refresh the badge now
  }

  function toggle() {
    if (!panel.hidden) return close();
    var state = remembered();
    open(state && state.user, state && state.product);
  }

  fab.addEventListener("click", function (event) { event.preventDefault(); toggle(); });
  fab.addEventListener("keydown", function (event) {
    if (event.key === " ") { event.preventDefault(); toggle(); } // it is a link
  });
  back.addEventListener("click", function () { showList(); heading.focus(); });
  panel.querySelector("[data-chat-close]").addEventListener("click", close);

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-chat-user]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    event.preventDefault();
    open(link.dataset.chatUser, link.dataset.chatProduct, link);
  });
  // On a phone the panel covers the page a link inside it leads to.
  panel.addEventListener("click", function (event) {
    if (event.target.closest("a[href]") && phone.matches && remembered()) {
      remember(Object.assign(remembered(), { open: false }));
    }
  });

  panel.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { event.stopPropagation(); close(); return; }
    if (event.key !== "Tab") return;
    var stops = Array.from(panel.querySelectorAll("a[href], button, textarea, [tabindex='0']"))
      .filter(function (node) { return !node.disabled && node.offsetParent; });
    var first = stops[0], last = stops[stops.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === heading)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });

  var state = remembered();
  if (state && state.open && !phone.matches) open(state.user, state.product);

  // --- Keep the button off the buttons people need ---------------------------
  var AVOID = "main a.btn, main button, [data-chat-user]";
  var queued = false;
  function dodge() {
    queued = false;
    // offset*: where the button rests, whatever it is moved to right now.
    var box = { top: fab.offsetTop, left: fab.offsetLeft, height: fab.offsetHeight, right: fab.offsetLeft + fab.offsetWidth };
    var top = box.top;
    var others = Array.from(document.querySelectorAll(AVOID))
      .map(function (node) { return node.getBoundingClientRect(); })
      .filter(function (r) { return r.width && r.right > box.left - 8 && r.left < box.right + 8; })
      .sort(function (a, b) { return b.top - a.top; });
    others.forEach(function (r) {
      if (r.top < top + box.height + 8 && r.bottom > top - 8) top = r.top - box.height - 8;
    });
    fab.style.translate = top > 80 ? "0 " + (top - box.top) + "px" : "";
  }
  function queueDodge() { if (!queued) { queued = true; requestAnimationFrame(dodge); } }
  window.addEventListener("scroll", queueDodge, { passive: true });
  window.addEventListener("resize", queueDodge);
  window.addEventListener("load", queueDodge);
  dodge();
})();
