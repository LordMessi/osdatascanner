/* Pages without a title of their own showed "| OSdatascanner" or only "OSdatascanner" in the
 * browser tab (T34). Such pages get their main heading in front, e.g. "Scannerjob | OSdatascanner",
 * so tabs, bookmarks and screen readers can tell pages apart (WCAG 2.4.2). */
(function () {
  "use strict";

  function fill() {
    var title = document.title.replace(/\s+/g, " ").trim();
    if (title !== "OSdatascanner" && title.indexOf("|") !== 0) {
      return;
    }
    var heading = document.querySelector("main h1, .content h1, h1");
    var text = heading ? heading.textContent.replace(/\s+/g, " ").trim() : "";
    if (text) {
      document.title = text + " | OSdatascanner";
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", fill);
  } else {
    fill();
  }
}());
