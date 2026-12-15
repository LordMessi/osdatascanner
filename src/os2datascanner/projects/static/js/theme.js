/* The colour theme: light, dark, or whatever the operating system uses (T17).
 *
 * Loaded in <head> before the page is drawn, so that it doesn't flash in the
 * wrong theme. The choice is kept in this browser only (localStorage): it's a
 * personal display preference, not a setting of the solution. */
(function () {
  "use strict";

  var KEY = "osds-theme";
  var CHOICES = ["system", "light", "dark"];
  var root = document.documentElement;

  function stored() {
    try {
      var value = window.localStorage.getItem(KEY);
      // Only ever one of the known values: anything else counts as "system"
      return CHOICES.indexOf(value) >= 0 ? value : "system";
    } catch (e) {
      return "system";  // Storage blocked by the browser
    }
  }

  function apply(choice) {
    if (choice === "system") {
      root.removeAttribute("data-theme");
    } else {
      root.setAttribute("data-theme", choice);
    }
  }

  function save(choice) {
    try {
      window.localStorage.setItem(KEY, choice);
    } catch (e) {
      // Not remembered, but still applied to this page
    }
  }

  // Shows the current choice on a toggle button. Its labels come from the
  // template (data-label-system etc.), so they're translated there.
  function label(button, choice) {
    var text = button.getAttribute("data-label-" + choice) || choice;
    var target = button.querySelector("[data-theme-label]");
    if (target) {
      target.textContent = text;
    }
    button.setAttribute("aria-label", button.getAttribute("data-label-prefix") + ": " + text);
    button.setAttribute("title", button.getAttribute("data-label-prefix") + ": " + text);
  }

  // Kept here too, so the button works even where the browser won't store it
  var current = stored();
  apply(current);

  document.addEventListener("DOMContentLoaded", function () {
    var buttons = document.querySelectorAll("[data-theme-toggle]");
    Array.prototype.forEach.call(buttons, function (button) {
      label(button, current);
      button.addEventListener("click", function (event) {
        event.preventDefault();
        current = CHOICES[(CHOICES.indexOf(current) + 1) % CHOICES.length];
        save(current);
        apply(current);
        Array.prototype.forEach.call(buttons, function (other) {
          label(other, current);
        });
      });
    });
  });
}());
