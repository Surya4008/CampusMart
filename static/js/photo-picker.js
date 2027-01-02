// The photo part of the sell form: previews, order and removal. It fills in the
// same inputs the form has without JavaScript (see seller/_photo_fields.html).
// Photos are made smaller before they are sent, because phone photos are often
// larger than the host accepts and the site keeps a 1000x1000 copy anyway.
(function () {
  "use strict";
  var SIDE = 1000;
  var box = document.querySelector("[data-photos]");
  if (!box || !window.createImageBitmap || !window.DataTransfer) return;

  var input = box.querySelector("input[type=file]");
  var list = box.querySelector("[data-tiles]");
  var note = box.querySelector("[data-note]");
  var controls = box.querySelector("template");
  var submit = input.form.querySelector("button[type=submit]");
  var maxPhotos = Number(box.dataset.maxPhotos);
  var maxBytes = Number(box.dataset.maxBytes);
  var files = new Map(); // tile -> new file

  function shrink(file) {
    return createImageBitmap(file, { imageOrientation: "from-image" }).then(function (image) {
      var scale = Math.min(1, SIDE / Math.min(image.width, image.height));
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      var context = canvas.getContext("2d");
      context.fillStyle = "#fff"; // JPEG has no transparency
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      image.close();
      return new Promise(function (resolve, reject) {
        canvas.toBlob(function (blob) {
          if (!blob) { reject(new Error("no image")); return; }
          resolve(new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }));
        }, "image/jpeg", 0.85);
      });
    });
  }

  function tiles() {
    return Array.from(list.children).filter(function (tile) { return !tile.hidden; });
  }

  // Writes the order on screen into the form.
  function update() {
    var chosen = new DataTransfer();
    var all = tiles();
    all.forEach(function (tile, i) {
      var number = i + 1;
      var position = tile.querySelector("[name^=position-]");
      if (files.has(tile)) {
        position.name = "position-new-" + chosen.files.length;
        chosen.items.add(files.get(tile));
      }
      position.value = number;
      tile.querySelector("img").alt = "Photo " + number;
      tile.querySelector("[data-cover]").hidden = i > 0;
      var earlier = tile.querySelector("[data-move='-1']");
      var later = tile.querySelector("[data-move='1']");
      earlier.disabled = i === 0;
      later.disabled = number === all.length;
      earlier.setAttribute("aria-label", "Move photo " + number + " earlier");
      later.setAttribute("aria-label", "Move photo " + number + " later");
      tile.querySelector("[data-remove]").setAttribute("aria-label", "Remove photo " + number);
    });
    input.files = chosen.files;
    input.required = !all.length;
  }

  function addControls(tile) {
    tile.classList.add("position-relative");
    tile.append(controls.content.cloneNode(true));
  }

  function addTile(file) {
    var tile = document.createElement("li");
    var frame = document.createElement("div");
    var image = document.createElement("img");
    var position = document.createElement("input");
    frame.className = "ratio ratio-1x1 cm-photo";
    image.className = "object-fit-cover";
    image.src = URL.createObjectURL(file);
    position.type = "hidden";
    position.name = "position-new-0";
    frame.append(image);
    tile.append(frame, position);
    addControls(tile);
    files.set(tile, file);
    list.append(tile);
  }

  function newBytes() {
    var total = 0;
    files.forEach(function (file) { total += file.size; });
    return total;
  }

  input.addEventListener("change", function () {
    var picked = Array.from(input.files);
    var room = maxPhotos - tiles().length;
    var problems = [];
    if (picked.length > room) problems.push("You can add up to " + maxPhotos + " photos.");
    submit.disabled = true; // wait until the smaller copies are ready
    picked.slice(0, Math.max(room, 0)).reduce(function (before, file) {
      return before
        .then(function () { return shrink(file); })
        .then(function (small) {
          if (newBytes() + small.size > maxBytes) problems.push(file.name + " is too large.");
          else addTile(small);
        })
        .catch(function () { problems.push(file.name + " isn't a photo we can read."); });
    }, Promise.resolve()).then(function () {
      note.textContent = problems.join(" ");
      update();
      submit.disabled = false;
    });
  });

  list.addEventListener("click", function (event) {
    var button = event.target.closest("button");
    if (!button) return;
    var tile = button.closest("li");
    if (button.dataset.move) {
      var all = tiles();
      var step = Number(button.dataset.move);
      var neighbour = all[all.indexOf(tile) + step];
      if (step < 0) neighbour.before(tile); else neighbour.after(tile);
      update();
      // Moving a button in the page, or disabling it, loses the focus.
      (button.disabled ? tile.querySelector("[data-move]:not(:disabled)") : button).focus();
      return;
    }
    if (files.has(tile)) {
      URL.revokeObjectURL(tile.querySelector("img").src);
      files.delete(tile);
      tile.remove();
    } else {
      tile.querySelector("[name=remove]").checked = true;
      tile.hidden = true;
    }
    note.textContent = "";
    update();
    input.focus();
  });

  // Saved photos: sort by the numbers in the form, then swap inputs for buttons.
  Array.from(list.children)
    .sort(function (a, b) {
      return a.querySelector("[name^=position-]").value - b.querySelector("[name^=position-]").value;
    })
    .forEach(function (tile) {
      tile.querySelector("[data-plain]").hidden = true;
      tile.hidden = tile.querySelector("[name=remove]").checked;
      addControls(tile);
      list.append(tile);
    });
  update();
})();
