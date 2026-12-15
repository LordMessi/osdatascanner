// Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
// SPDX-License-Identifier: MPL-2.0
//
// Scanner job forms, "Rules from scanning packs": while a whole pack is ticked, its rules are
// shown as ticked and can't be changed one by one (the whole pack includes them). The page may
// load this file more than once, and htmx swaps the list when the organisation changes.

(function () {
  "use strict";
  if (window.scanPackChoiceLoaded) {
    return;
  }
  window.scanPackChoiceLoaded = true;

  function rulesOf(packBox) {
    const pack = CSS.escape(packBox.dataset.scanPack);
    return document.querySelectorAll(`input[data-scan-pack-rule="${pack}"]`);
  }

  function sync(packBox) {
    rulesOf(packBox).forEach((ruleBox) => {
      if (packBox.checked) {
        ruleBox.dataset.ownChoice = ruleBox.dataset.ownChoice ?? String(ruleBox.checked);
        ruleBox.checked = true;
        ruleBox.disabled = true;
      } else if (ruleBox.disabled) {
        ruleBox.disabled = false;
        ruleBox.checked = ruleBox.dataset.ownChoice === "true";
        delete ruleBox.dataset.ownChoice;
      }
    });
  }

  function syncAll() {
    document.querySelectorAll("input[data-scan-pack]").forEach(sync);
  }

  document.addEventListener("change", (event) => {
    if (event.target instanceof HTMLInputElement && event.target.dataset.scanPack) {
      sync(event.target);
    }
  });
  document.addEventListener("DOMContentLoaded", syncAll);
  document.addEventListener("htmx:afterSettle", syncAll);
  if (document.readyState !== "loading") {
    syncAll();
  }
})();
