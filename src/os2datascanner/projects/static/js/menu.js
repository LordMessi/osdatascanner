/* The left menu, collapsed to its icons or shown in full (T54).
 *
 * Only in the looks other than Classic; the styles do the rest. Loaded in <head>
 * before the page is drawn, so a collapsed menu doesn't flash open. The choice is
 * kept in this browser only (localStorage): it's a personal display preference,
 * not a setting of the solution. */
(function () {
  "use strict";

  var KEY = "osds-menu-collapsed";
  var root = document.documentElement;

  function stored() {
    try {
      return window.localStorage.getItem(KEY) === "1";
    } catch (e) {
      return false;  // Storage blocked by the browser
    }
  }

  function save(collapsed) {
    try {
      window.localStorage.setItem(KEY, collapsed ? "1" : "0");
    } catch (e) {
      // Not remembered, but still applied to this page
    }
  }

  function apply(collapsed) {
    if (collapsed) {
      root.setAttribute("data-menu-collapsed", "");
    } else {
      root.removeAttribute("data-menu-collapsed");
    }
  }

  // Shows the current state on the button. Its labels come from the template
  // (data-label-collapse, data-label-expand), so they're translated there.
  function label(button, collapsed) {
    var text = button.getAttribute(collapsed ? "data-label-expand" : "data-label-collapse");
    button.setAttribute("aria-expanded", collapsed ? "false" : "true");
    button.setAttribute("aria-label", text);
    button.setAttribute("title", text);
    var target = button.querySelector("[data-menu-label]");
    if (target) {
      target.textContent = text;
    }
  }

  function labelAll() {
    var collapsed = root.hasAttribute("data-menu-collapsed");
    Array.prototype.forEach.call(document.querySelectorAll("[data-menu-collapse]"), function (button) {
      label(button, collapsed);
    });
  }

  apply(stored());

  // Delegated, so buttons in menus that htmx puts on the page later work too
  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-menu-collapse]");
    if (!button) {
      return;
    }
    event.preventDefault();
    var collapsed = !root.hasAttribute("data-menu-collapsed");
    save(collapsed);
    apply(collapsed);
    labelAll();
  });

  document.addEventListener("DOMContentLoaded", labelAll);
  document.addEventListener("htmx:afterSettle", labelAll);
}());
