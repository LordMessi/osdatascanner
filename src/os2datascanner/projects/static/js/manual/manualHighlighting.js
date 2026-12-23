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

// Marks the section being read in the table of contents, and scrolls the contents list so
// that the mark stays in view
function setUpContentsFollowing() {
  const contents = document.querySelector(".manual .table-of-content");
  if (!contents) {
    return;
  }
  const entries = [...contents.querySelectorAll("a[href^='#']")]
    .map(link => ({ link, target: document.getElementById(link.hash.slice(1)) }))
    .filter(entry => entry.target);
  let current = null;
  let waiting = false;

  function update() {
    waiting = false;
    // The last section whose start has passed the upper part of the window
    const line = window.innerHeight / 4;
    let found = entries[0];
    entries.forEach(entry => {
      if (entry.target.getBoundingClientRect().top <= line) {
        found = entry;
      }
    });
    if (!found || found === current) {
      return;
    }
    if (current) {
      current.link.classList.remove("current");
      current.link.removeAttribute("aria-current");
    }
    current = found;
    current.link.classList.add("current");
    current.link.setAttribute("aria-current", "location");
    // Scroll the list only, never the page
    const list = contents.getBoundingClientRect();
    const mark = current.link.getBoundingClientRect();
    if (mark.top < list.top + 40 || mark.bottom > list.bottom - 40) {
      contents.scrollTop += mark.top - list.top - list.height / 3;
    }
  }

  // Capture, as the page may be scrolled by an element other than the window
  document.addEventListener("scroll", event => {
    if (event.target !== contents && !waiting) {
      waiting = true;
      window.requestAnimationFrame(update);
    }
  }, { capture: true, passive: true });
  update();
}

function setUpManual() {
  setUpManualHighlighting();
  setUpContentsFollowing();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", setUpManual);
} else {
  setUpManual();
}
