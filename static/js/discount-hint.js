// Sell form: shows the discount buyers will see. The server works it out again.
(function () {
  "use strict";
  var actual = document.getElementById("id_actual_price");
  var current = document.getElementById("id_price");
  if (!actual || !current) return;
  var note = document.createElement("div");
  note.className = "small fw-semibold mt-1";
  note.setAttribute("aria-live", "polite");
  current.insertAdjacentElement("afterend", note);

  function paise(input) { return Math.round(parseFloat(input.value) * 100); }
  function update() {
    var was = paise(actual), now = paise(current);
    var text = "", wrong = false;
    if (was > 0 && now > 0) {
      var off = Math.floor((was - now) * 100 / was);
      wrong = now > was;
      if (wrong) text = "The current price can't be more than the actual price.";
      else text = off >= 1 ? "Buyers will see: " + off + "% off" : "No discount will be shown.";
    }
    note.textContent = text;
    note.classList.toggle("text-danger", wrong);
    note.classList.toggle("cm-discount", !wrong);
  }
  actual.addEventListener("input", update);
  current.addEventListener("input", update);
  update();
})();
