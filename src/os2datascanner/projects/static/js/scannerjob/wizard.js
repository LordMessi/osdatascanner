/* The scanner job wizard (T45).
 *
 * New scanner jobs: the form's sections are shown one step at a time, with Back and Next,
 * and a last step that lists everything before saving. The form, its checks and its saving
 * are unchanged: this script only shows and hides parts of it. Without JavaScript the whole
 * form is shown as one page, as before.
 *
 * Editing: the step list links to each part of the form. */
(function () {
  "use strict";

  const form = document.getElementById("scanner-form");
  const nav = document.querySelector("[data-wizard-steps]");
  if (!form || !nav) {
    return;
  }

  const ORDER = ["connection", "scope", "rules", "options", "review"];
  const text = nav.dataset;
  const sectionsOf = name => Array.from(form.querySelectorAll(`[data-wizard-step="${name}"]`));
  const fieldsIn = el => Array.from(
    el.querySelectorAll("input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea"));

  // Steps with nothing to fill in for this kind of source are left out
  const steps = ORDER.filter(name => name === "review" ?
    sectionsOf(name).length > 0 : sectionsOf(name).some(section => fieldsIn(section).length > 0));

  let number = nav.querySelector('[data-step="type"]') ? 2 : 1;
  nav.querySelectorAll("[data-step]").forEach(item => {
    const name = item.dataset.step;
    if (name === "type") {
      return;
    }
    if (!steps.includes(name)) {
      item.hidden = true;
      return;
    }
    item.querySelector(".wizard-steps__number").textContent = number++;
    const first = sectionsOf(name)[0];
    if (first && !first.id) {
      first.id = `step-${name}`;
    }
  });

  if (!form.classList.contains("form--wizard")) {
    return;  // Editing: the list only links to the parts of the page
  }

  const back = form.querySelector("[data-wizard-back]");
  const next = form.querySelector("[data-wizard-next]");
  const save = form.querySelector("[data-wizard-save]");
  let current = steps[0];

  // Hidden by the form's own toggles (not by the wizard), so not part of the job
  function isShown(el, section) {
    for (let node = el; node && node !== section; node = node.parentElement) {
      if (node.hidden || node.style.display === "none") {
        return false;
      }
    }
    return true;
  }

  function labelFor(field) {
    const byFor = field.id && form.querySelector(`label[for="${CSS.escape(field.id)}"]`);
    const group = field.closest(".form__group, .form-widget");
    const label = byFor || (group && group.querySelector("label"));
    return (label ? label.textContent : field.name).replace(/\s+/g, " ").trim();
  }

  function valueOf(field) {
    if (field.type === "checkbox") {
      return field.checked ? text.textYes : text.textNo;
    }
    if (field.type === "radio") {
      return field.checked ? labelFor(field) : null;
    }
    if (field.type === "password") {
      return field.value ? text.textSecret : text.textEmpty;
    }
    if (field.type === "file") {
      return field.files.length ? Array.from(field.files).map(f => f.name).join(", ") : null;
    }
    if (field.tagName === "SELECT") {
      const chosen = Array.from(field.selectedOptions).map(o => o.textContent.trim()).filter(Boolean);
      return chosen.length ? chosen.join(", ") : text.textEmpty;
    }
    return field.value.trim() || text.textEmpty;
  }

  function stepTitle(name) {
    const item = nav.querySelector(`[data-step="${name}"] .wizard-steps__label`);
    return item ? item.textContent.trim() : name;
  }

  // The review: every shown field of every step, as text (never as HTML)
  function buildReview() {
    const list = document.getElementById("wizard-review");
    list.replaceChildren();
    steps.filter(name => name !== "review").forEach(name => {
      const heading = document.createElement("dt");
      heading.className = "wizard-review__step";
      heading.textContent = stepTitle(name);
      list.append(heading);
      const seen = new Set();
      sectionsOf(name).forEach(section => fieldsIn(section).forEach(field => {
        if (!isShown(field, section) || (field.type === "radio" && !field.checked)) {
          return;
        }
        const label = labelFor(field);
        const value = valueOf(field);
        if (value === null || seen.has(label)) {
          return;
        }
        seen.add(label);
        const row = document.createElement("dd");
        row.className = "wizard-review__row";
        const term = document.createElement("span");
        term.className = "wizard-review__label";
        term.textContent = label;
        const detail = document.createElement("span");
        detail.className = "wizard-review__value";
        detail.textContent = value;
        row.append(term, detail);
        list.append(row);
      }));
    });
  }

  // Fields marked as required in the current step must be filled in before Next: by a
  // "required" label (the older form) or the required attribute (the grouped form)
  function requiredIn(section) {
    const fields = new Set(section.querySelectorAll("[required]"));
    section.querySelectorAll("label.required-form[for]").forEach(label => {
      const field = document.getElementById(label.getAttribute("for"));
      if (field) {
        fields.add(field);
      }
    });
    return Array.from(fields);
  }

  function missingIn(name) {
    const missing = [];
    sectionsOf(name).forEach(section => {
      requiredIn(section).forEach(field => {
        if (!isShown(field, section) || field.type === "password" || field.disabled) {
          return;  // A secret may be left empty on purpose; the server checks it
        }
        const empty = field.tagName === "SELECT" ?
          !Array.from(field.selectedOptions).some(o => o.value) : !field.value.trim();
        const group = field.closest(".form__group, .form-widget");
        const old = group && group.querySelector(".wizard-required");
        if (old) {
          old.remove();
        }
        if (empty) {
          missing.push(field);
          if (group) {
            group.classList.add(group.classList.contains("form-widget") ? "error" : "has-error");
            const note = document.createElement("span");
            note.className = "form__help-text wizard-required";
            note.textContent = text.textRequired;
            group.append(note);
          }
        }
      });
    });
    return missing;
  }

  function show(name, {focus = true} = {}) {
    current = name;
    ORDER.forEach(step => sectionsOf(step).forEach(section => {
      section.hidden = step !== name;
    }));
    const index = steps.indexOf(name);
    back.hidden = index === 0;
    next.hidden = index === steps.length - 1;
    save.hidden = name !== "review";
    nav.querySelectorAll("[data-step]").forEach(item => {
      const step = item.dataset.step;
      const at = steps.indexOf(step);
      item.classList.toggle("wizard-steps__item--current", step === name);
      item.classList.toggle("wizard-steps__item--done", step === "type" || (at > -1 && at < index));
      const link = item.querySelector(".wizard-steps__link");
      if (step === name) {
        link.setAttribute("aria-current", "step");
      } else {
        link.removeAttribute("aria-current");
      }
    });
    if (name === "review") {
      buildReview();
    }
    if (focus) {
      const heading = sectionsOf(name)[0].querySelector("h3");
      if (heading) {
        heading.setAttribute("tabindex", "-1");
        heading.focus({preventScroll: true});
      }
      nav.scrollIntoView({block: "start", behavior: "smooth"});
    }
  }

  next.addEventListener("click", () => {
    const missing = missingIn(current);
    if (missing.length) {
      missing[0].focus();
      return;
    }
    show(steps[steps.indexOf(current) + 1]);
  });
  back.addEventListener("click", () => show(steps[steps.indexOf(current) - 1]));

  nav.querySelectorAll("[data-step]").forEach(item => {
    const step = item.dataset.step;
    if (step === "type" || !steps.includes(step)) {
      return;
    }
    item.querySelector(".wizard-steps__link").addEventListener("click", event => {
      event.preventDefault();
      show(step);
    });
  });

  // Enter in a text field goes to the next step instead of saving half a job
  form.addEventListener("keydown", event => {
    if (event.key === "Enter" && current !== "review" && event.target.tagName === "INPUT") {
      event.preventDefault();
      next.click();
    }
  });

  // After a failed save: open the first step with an error
  const withError = steps.find(name => sectionsOf(name).some(s => s.querySelector(".has-error, .errorlist, .form-widget.error")));
  show(withError || steps[0], {focus: Boolean(withError)});
})();
