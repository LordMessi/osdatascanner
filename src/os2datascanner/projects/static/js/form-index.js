/* The "Klar" look (T34): long forms get a numbered index of their sections beside them, built
 * from the sections' headings (fieldset.form__fieldset > h3), so no form needs changing. Only
 * forms with three or more visible sections get one. */
(function () {
  "use strict";

  var MIN_SECTIONS = 3;

  function build() {
    if (document.documentElement.getAttribute("data-ui-theme") !== "clear") {
      return;
    }
    var template = document.getElementById("form-index-label");
    var label = template ? (template.content || template).textContent.trim() : "";
    Array.prototype.forEach.call(document.querySelectorAll("form.form"), function (form, f) {
      // The first heading of each section, directly in it or in its legend
      var headings = [];
      Array.prototype.forEach.call(form.querySelectorAll("fieldset"), function (fieldset) {
        var h = fieldset.querySelector("h3");
        if (h && h.closest("fieldset") === fieldset && h.offsetParent !== null &&
            h.textContent.trim() !== "") {
          headings.push(h);
        }
      });
      if (headings.length < MIN_SECTIONS) {
        return;
      }

      var nav = document.createElement("nav");
      nav.className = "form-index";
      nav.setAttribute("aria-label", label);
      var title = document.createElement("p");
      title.className = "form-index__title";
      title.textContent = label;
      nav.appendChild(title);
      var list = document.createElement("ol");

      headings.forEach(function (heading, i) {
        if (!heading.id) {
          heading.id = "section-" + (f + 1) + "-" + (i + 1);
        }
        heading.classList.add("form-index__heading");
        heading.setAttribute("data-section", (i + 1) + ". ");
        var item = document.createElement("li");
        var link = document.createElement("a");
        link.href = "#" + heading.id;
        link.textContent = heading.textContent.trim();
        item.appendChild(link);
        list.appendChild(item);
      });
      nav.appendChild(list);

      // The form and its index side by side; the form keeps its own elements and listeners
      var layout = document.createElement("div");
      layout.className = "form-with-index";
      form.parentNode.insertBefore(layout, form);
      layout.appendChild(form);
      layout.appendChild(nav);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", build);
  } else {
    build();
  }
}());
