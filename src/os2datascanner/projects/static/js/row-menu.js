/* Small helpers for the "Klar" look (T34). Closes an open row menu (<details class="row-menu">, the "Klar" look, T34) when the user
 * clicks elsewhere or presses Escape. Opening and closing it by its own button needs no
 * script. */
(function () {
  "use strict";

  function closeAll(except) {
    var open = document.querySelectorAll("details.row-menu[open]");
    Array.prototype.forEach.call(open, function (menu) {
      if (menu !== except) {
        menu.removeAttribute("open");
      }
    });
  }

  document.addEventListener("click", function (event) {
    closeAll(event.target.closest ? event.target.closest("details.row-menu") : null);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      var open = document.querySelector("details.row-menu[open]");
      closeAll(null);
      if (open) {
        open.querySelector("summary").focus();
      }
    }
  });

  // Forms that delete something ask first (data-confirm holds the question)
  document.addEventListener("submit", function (event) {
    var question = event.target.getAttribute && event.target.getAttribute("data-confirm");
    if (question && !window.confirm(question)) {
      event.preventDefault();
    }
  });

  // A drop-down that opens the chosen page (the scanner types in the "Klar" look)
  document.addEventListener("change", function (event) {
    if (event.target.matches && event.target.matches("select[data-navigate]")) {
      window.location.href = event.target.value;
    }
  });
}());
