// The Rules page of the "Klar" look (T62): search, kind of data and on/off filter the rules
// in place. Without JavaScript every rule is shown.
(function () {
  const filters = document.querySelector("[data-rule-filters]");
  if (!filters) {
    return;
  }
  const search = filters.querySelector("[data-rule-search]");
  const category = filters.querySelector("[data-rule-category]");
  const showButtons = filters.querySelectorAll("[data-rule-show]");
  let show = "all";

  function apply() {
    const q = search.value.trim().toLowerCase();
    const cat = category.value;
    let anyShown = false;
    document.querySelectorAll("[data-rule-group]").forEach((group) => {
      let groupShown = false;
      group.querySelectorAll("[data-rule-row]").forEach((row) => {
        const on = row.dataset.on === "1";
        const visible = (!q || row.dataset.text.includes(q))
          && (!cat || row.dataset.categories.split(" ").includes(cat))
          && (show === "all" || (show === "on") === on);
        row.hidden = !visible;
        groupShown = groupShown || visible;
      });
      // A group with no matching rows is hidden while filtering; empty groups stay otherwise
      const filtering = q || cat || show !== "all";
      group.hidden = filtering && !groupShown;
      anyShown = anyShown || !group.hidden;
    });
    // Matches among the packs that aren't switched on are shown by opening their fold
    const off = document.querySelector("[data-rule-off]");
    if (off) {
      const filtering = q || cat || show !== "all";
      const offShown = [...off.querySelectorAll("[data-rule-group]")].some((g) => !g.hidden);
      off.hidden = filtering && !offShown;
      if (filtering && offShown) {
        off.open = true;
      }
    }
    const none = document.querySelector("[data-rule-none]");
    if (none) {
      none.hidden = anyShown;
    }
  }

  search.addEventListener("input", apply);
  category.addEventListener("change", apply);
  showButtons.forEach((button) => {
    button.addEventListener("click", () => {
      show = button.dataset.ruleShow;
      showButtons.forEach((b) => {
        b.classList.toggle("is-active", b === button);
        b.setAttribute("aria-pressed", String(b === button));
      });
      apply();
    });
  });
}());
