// Product cards with several photos: move the mouse across the picture, swipe
// it, or use the arrow keys. The extra photos load the first time that happens.
(function () {
  "use strict";
  var SWIPE = 30; // pixels
  document.querySelectorAll("[data-card-photos]").forEach(setUp);

  function setUp(box) {
    var card = box.closest(".product-card");
    var frame = box.querySelector(".cm-photo");
    var dots = box.querySelectorAll(".cm-dots i");
    var urls = JSON.parse(box.dataset.cardPhotos);
    var images = [frame.querySelector("img")];
    var current = 0;

    function load() {
      if (images.length > 1) return;
      urls.slice(1).forEach(function (url) {
        var image = document.createElement("img");
        image.alt = "";
        image.className = "object-fit-cover cm-extra-photo";
        image.addEventListener("load", reveal);
        image.src = url;
        frame.append(image);
        images.push(image);
      });
    }
    // The photo before stays visible until the next one has arrived.
    function reveal() {
      if (!images[current].complete || !images[current].naturalWidth) return;
      images.forEach(function (image, i) { if (i) image.classList.toggle("on", i === current); });
    }
    function show(index) {
      index = Math.max(0, Math.min(urls.length - 1, index));
      if (index) load();
      if (index === current) return;
      current = index;
      dots.forEach(function (dot, i) { dot.classList.toggle("on", i === index); });
      reveal();
    }

    // --- Mouse: one zone per photo. Listens on the card because the heart and
    // share buttons lie on top of the picture.
    card.addEventListener("pointermove", function (event) {
      if (event.pointerType !== "mouse") return;
      var area = frame.getBoundingClientRect();
      if (event.clientY > area.bottom) { show(0); return; }
      load();
      show(Math.floor((event.clientX - area.left) / area.width * urls.length));
    });
    card.addEventListener("pointerleave", function (event) {
      if (event.pointerType === "mouse") show(0);
    });

    // --- Touch: swipe sideways; up and down still scrolls the page (see
    // touch-action in the CSS), and a tap still opens the product.
    var startX = null, swiped = false;
    frame.addEventListener("pointerdown", function (event) {
      swiped = false;
      startX = event.pointerType === "mouse" ? null : event.clientX;
    });
    frame.addEventListener("pointermove", function (event) {
      if (startX !== null && Math.abs(event.clientX - startX) > 8) load();
    });
    frame.addEventListener("pointerup", function (event) {
      if (startX === null) return;
      var moved = event.clientX - startX;
      startX = null;
      if (Math.abs(moved) < SWIPE) return;
      swiped = true;
      show(current + (moved < 0 ? 1 : -1));
    });
    frame.addEventListener("pointercancel", function () { startX = null; });
    frame.addEventListener("click", function (event) {
      if (swiped) event.preventDefault();
      swiped = false;
    });
    frame.addEventListener("dragstart", function (event) { event.preventDefault(); });

    // --- Keyboard: while anything in the card has the focus.
    card.addEventListener("keydown", function (event) {
      var step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      show(current + step);
    });
    card.addEventListener("focusout", function (event) {
      if (!card.contains(event.relatedTarget) && !card.matches(":hover")) show(0);
    });
  }
})();
