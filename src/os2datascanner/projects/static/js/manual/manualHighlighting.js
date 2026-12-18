function highlightAnchorElement(id) {
  // Only links to a heading on this page (not the menu's links to other pages)
  const requestedEl = id && id.length > 1 ? document.getElementById(id.slice(1)) : null;
  if (!requestedEl) {
    return;
  }
  document.querySelectorAll("h2,h1").forEach(el => {
    el.classList.remove("highlighted");
  });
  requestedEl.classList.add("highlighted");
}

function setUpManualHighlighting() {
  if (window.location.hash) { highlightAnchorElement(window.location.hash); }
  document.querySelectorAll(".manual a[href^='#']").forEach(a => {
    a.addEventListener('click', () => {
      highlightAnchorElement(a.hash);
    });
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", setUpManualHighlighting);
} else {
  setUpManualHighlighting();
}
