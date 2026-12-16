// Group pickers for the Microsoft Graph import settings: the search results
// (loaded by htmx) fill in the hidden group ID and name fields.
(function () {
  "use strict";

  function pickerFor(name) {
    return document.querySelector('.group-picker[data-picker="' + name + '"]');
  }

  // The owner settings only apply to Microsoft 365 groups. The server
  // checks this again when the form is saved.
  function showM365(show) {
    document.querySelectorAll(".msgraph-m365-only").forEach(function (part) {
      part.hidden = !show;
    });
    if (!show) {
      var relation = document.getElementById("id_m365_relation");
      var owners = document.getElementById("id_owners_are_managers");
      if (relation) {
        relation.value = "members";
      }
      if (owners) {
        owners.checked = false;
      }
    }
  }

  // Linking roles to a group (T57): only a Microsoft 365 group (not a dynamic one) can give
  // its owners the roles, and only a security group can hold other groups. The server
  // decides again from the group itself when the form is saved.
  function showRoleChoices(m365) {
    document.querySelectorAll(".role-m365-only").forEach(function (part) {
      part.hidden = !m365;
    });
    document.querySelectorAll(".role-security-only").forEach(function (part) {
      part.hidden = m365;
    });
    if (!m365) {
      var members = document.querySelector('input[name="membership"][value="members"]');
      if (members) {
        members.checked = true;
      }
    }
  }

  function choose(picker, id, name) {
    document.getElementById(picker.dataset.idField).value = id;
    document.getElementById(picker.dataset.nameField).value = name;
    // textContent, never innerHTML: group names come from Entra
    picker.querySelector(".group-picker__name").textContent = name || picker.dataset.noneText;
    var clear = picker.querySelector(".group-picker__clear");
    if (clear) {
      clear.hidden = !id;
    }
    picker.querySelector(".group-picker__results").replaceChildren();
    picker.querySelector(".group-picker__search").value = "";
  }

  document.addEventListener("click", function (event) {
    var result = event.target.closest(".group-picker__result");
    if (result && !result.disabled) {
      choose(pickerFor(result.dataset.picker), result.dataset.id, result.dataset.name);
      if (result.dataset.picker === "group") {
        showM365(result.dataset.m365 === "1");
      }
      if (result.dataset.picker === "role") {
        showRoleChoices(result.dataset.m365 === "1" && result.dataset.dynamic !== "1");
      }
      return;
    }
    var clear = event.target.closest(".group-picker__clear");
    if (clear) {
      choose(pickerFor(clear.dataset.picker), "", "");
    }
  });

  // Enter in a search box searches instead of submitting the form
  document.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.target.classList.contains("group-picker__search")) {
      event.preventDefault();
    }
  });

  // A name rule for security groups only has no owners either
  document.addEventListener("change", function (event) {
    if (event.target.id === "id_group_type" && event.target.closest("form.form")) {
      showM365(event.target.value !== "security");
    }
  });

  document.addEventListener("submit", function (event) {
    var message = event.target.dataset && event.target.dataset.confirm;
    if (message && !window.confirm(message)) {
      event.preventDefault();
    }
  });
})();
