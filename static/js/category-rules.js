// Sell form: shows the rule of the chosen category. Without this file every rule
// is listed under the category field.
(function () {
  "use strict";
  var select = document.getElementById("id_category");
  var rules = document.querySelectorAll("[data-rule-for]");
  if (!select || !rules.length) return;
  rules[0].parentElement.setAttribute("aria-live", "polite");
  function update() {
    rules.forEach(function (rule) {
      rule.hidden = rule.dataset.ruleFor !== select.value;
    });
  }
  select.addEventListener("change", update);
  window.addEventListener("pageshow", update); // Back can restore a choice
  update();
})();
