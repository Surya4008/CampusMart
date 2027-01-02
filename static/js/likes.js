// Hearts without a page reload. Without this file they are normal forms.
(function () {
  "use strict";
  if (!window.fetch) return;

  function show(button, liked, count) {
    var label = "Like " + button.dataset.name;
    if (count) label += ", " + count + (count === 1 ? " like" : " likes");
    button.setAttribute("aria-pressed", String(liked));
    button.setAttribute("aria-label", label);
    button.querySelector(".bi").className = "bi " + (liked ? "bi-heart-fill" : "bi-heart");
    var number = button.querySelector("[data-like-count]");
    number.textContent = count;
    number.hidden = !count;
  }

  // Capturing, so that campusmart.js sees the form as already handled.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.classList.contains("js-like")) return;
    event.preventDefault();
    if (form.dataset.sending) return;
    form.dataset.sending = "1";
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
      credentials: "same-origin"
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.login) { window.location.href = data.login; return; }
        if (data.error) { CampusMart.toast(data.error, "warning"); return; }
        // The same item can be on the page twice, e.g. Featured and Latest.
        document.querySelectorAll("form.js-like").forEach(function (other) {
          if (other.action === form.action) show(other.querySelector("button"), data.liked, data.count);
        });
      })
      .catch(function () { CampusMart.toast("Couldn't save your like. Try again.", "danger"); })
      .finally(function () { delete form.dataset.sending; });
  }, true);
})();
