// The role page's tabs (T59). Without this script every panel shows, one below the other.
// Each tab with checkboxes counts the ticked ones: "(n)" after the tab's total.
(function () {
  "use strict";

  function setUp(root) {
    var bar = root.querySelector('[role="tablist"]');
    var tabs = Array.prototype.slice.call(bar.querySelectorAll('[role="tab"]'));
    var panels = tabs.map(function (tab) {
      return document.getElementById(tab.getAttribute("aria-controls"));
    });

    function show(index, focus) {
      tabs.forEach(function (tab, i) {
        var on = i === index;
        tab.classList.toggle("active", on);
        tab.setAttribute("aria-selected", on ? "true" : "false");
        tab.tabIndex = on ? 0 : -1;
        panels[i].hidden = !on;
      });
      if (focus) {
        tabs[index].focus();
      }
    }

    function count(index) {
      var panel = panels[index];
      var label = tabs[index].querySelector("[data-selected-count]");
      if (!label || !panel.hasAttribute("data-count-panel")) {
        return;
      }
      var boxes = panel.querySelectorAll('input[type="checkbox"]:not([data-select-all])');
      var ticked = panel.querySelectorAll(
          'input[type="checkbox"]:not([data-select-all]):checked').length;
      label.textContent = "(" + ticked + ")";
      label.classList.toggle("role-tabs__selected--some", ticked > 0);
      var all = panel.querySelector("[data-select-all]");
      if (all) {
        all.checked = ticked === boxes.length;
        all.indeterminate = ticked > 0 && ticked < boxes.length;
      }
    }

    tabs.forEach(function (tab, index) {
      tab.addEventListener("click", function () { show(index, false); });
      tab.addEventListener("keydown", function (event) {
        var step = {ArrowRight: 1, ArrowLeft: -1}[event.key];
        if (step) {
          event.preventDefault();
          show((index + step + tabs.length) % tabs.length, true);
        }
      });
      var panel = panels[index];
      panel.addEventListener("change", function (event) {
        if (event.target.hasAttribute("data-select-all")) {
          panel.querySelectorAll('input[type="checkbox"]:not([data-select-all])')
              .forEach(function (box) { box.checked = event.target.checked; });
        }
        count(index);
      });
      count(index);
    });

    // Open on the first tab with an error, so it isn't missed after saving
    var first = panels.findIndex(function (panel) {
      return panel.querySelector(".errorlist, .has-error");
    });
    bar.hidden = false;
    root.classList.add("role-tabs--active");
    show(first >= 0 ? first : 0, false);
    panels.forEach(function (panel, i) {
      if (panel.querySelector(".errorlist, .has-error")) {
        tabs[i].classList.add("role-tabs__tab--error");
      }
    });
  }

  document.querySelectorAll("[data-role-tabs]").forEach(setUp);
}());
