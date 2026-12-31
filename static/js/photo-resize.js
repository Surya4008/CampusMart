// Shrinks a chosen photo before upload: phone photos are often larger than the
// host accepts, and the site only keeps a 600x600 copy anyway.
(function () {
  "use strict";
  var MAX_SIDE = 1600;
  var input = document.querySelector("input[type=file][data-max-bytes]");
  if (!input || !window.createImageBitmap || !window.DataTransfer) return;

  var maxBytes = Number(input.dataset.maxBytes);
  var button = input.form.querySelector("button[type=submit]");
  var note = document.createElement("div");
  note.className = "text-danger small mt-1";
  note.setAttribute("role", "alert");
  input.insertAdjacentElement("afterend", note);

  function shrink(file) {
    return createImageBitmap(file, { imageOrientation: "from-image" }).then(function (image) {
      var scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      var context = canvas.getContext("2d");
      context.fillStyle = "#fff"; // JPEG has no transparency
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      return new Promise(function (resolve, reject) {
        canvas.toBlob(function (blob) {
          if (blob) resolve(blob); else reject(new Error("no image"));
        }, "image/jpeg", 0.85);
      });
    });
  }

  input.addEventListener("change", function () {
    var file = input.files[0];
    note.textContent = "";
    if (!file || file.size <= maxBytes) return;
    button.disabled = true; // wait until the smaller copy is ready
    shrink(file)
      .then(function (blob) {
        if (blob.size > maxBytes) throw new Error("still too large");
        var files = new DataTransfer();
        files.items.add(new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }));
        input.files = files.files;
      })
      .catch(function () {
        input.value = "";
        note.textContent = "This photo is too large. Choose one smaller than 4 MB.";
      })
      .finally(function () { button.disabled = false; });
  });
})();
