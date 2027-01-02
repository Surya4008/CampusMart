// The full conversation page (/messages/u/<id>/).
(function () {
  "use strict";
  var page = document.getElementById("chat-page");
  if (page && window.fetch) CampusChat.openThread(page, page.dataset.threadUrl);
})();
