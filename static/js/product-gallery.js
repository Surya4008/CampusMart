// Marks the thumbnail of the photo on show and scrolls sideways only. Without
// this file the thumbnails are ordinary #photo-2 links.
(function () {
  "use strict";
  var strip = document.querySelector("[data-gallery]");
  var thumbs = Array.from(document.querySelectorAll("[data-thumbs] a"));
  if (!strip || !thumbs.length) return;
  var still = window.matchMedia("(prefers-reduced-motion: reduce)");

  function mark() {
    var current = Math.round(strip.scrollLeft / strip.clientWidth);
    thumbs.forEach(function (thumb, i) {
      if (i === current) thumb.setAttribute("aria-current", "true");
      else thumb.removeAttribute("aria-current");
    });
  }
  thumbs.forEach(function (thumb, i) {
    thumb.addEventListener("click", function (event) {
      event.preventDefault();
      strip.scrollTo({ left: i * strip.clientWidth, behavior: still.matches ? "auto" : "smooth" });
    });
  });
  strip.addEventListener("scroll", mark, { passive: true });
  mark();
})();
