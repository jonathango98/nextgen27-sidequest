// Wrapped cards (WRAP-010): swipe, tap Back or Next, or use the arrow keys to move between cards.
// Each card has its own address (#card-2), so a reload stays on the same card. The slide uses the
// motion tokens. With Reduce Motion on, cards change at once, with no sliding (UI-055).
(function () {
  "use strict";

  var SWIPE_MIN_PX = 40; // a sideways move shorter than this is a tap, not a swipe

  function wire(root) {
    var deck = root.querySelector("[data-deck]");
    var cards = Array.prototype.slice.call(deck.children);
    var nav = root.querySelector("[data-nav]");
    var prev = root.querySelector("[data-prev]");
    var next = root.querySelector("[data-next]");
    var count = root.querySelector("[data-count]");
    var current = 0;

    function fromHash() {
      var match = /^#card-(\d+)$/.exec(window.location.hash);
      var n = match ? parseInt(match[1], 10) - 1 : 0;
      return Math.min(Math.max(n, 0), cards.length - 1);
    }

    function show(index, keepAddress) {
      current = Math.min(Math.max(index, 0), cards.length - 1);
      // Phones without overflow: clip may scroll the deck to a #card-N address. Only the slide moves it.
      root.scrollLeft = 0;
      deck.style.setProperty("--wrapped-index", current);
      cards.forEach(function (card, i) {
        var away = i !== current;
        card.inert = away; // only the card on screen can be read or tabbed to
        card.setAttribute("aria-hidden", away ? "true" : "false");
      });
      prev.disabled = current === 0;
      next.disabled = current === cards.length - 1;
      count.textContent = current + 1 + " of " + cards.length;
      if (!keepAddress) {
        history.replaceState(null, "", "#card-" + (current + 1));
      }
    }

    root.classList.add("is-deck");
    nav.hidden = false;
    show(fromHash(), true);

    prev.addEventListener("click", function () {
      show(current - 1);
    });
    next.addEventListener("click", function () {
      show(current + 1);
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") show(current - 1);
      if (e.key === "ArrowRight") show(current + 1);
    });
    window.addEventListener("hashchange", function () {
      show(fromHash(), true);
    });

    // Swipe: left goes to the next card, right goes back. Up and down still scroll the page.
    var startX = null;
    var startY = null;
    deck.addEventListener("pointerdown", function (e) {
      startX = e.clientX;
      startY = e.clientY;
    });
    deck.addEventListener("pointerup", function (e) {
      if (startX === null) return;
      var dx = e.clientX - startX;
      var dy = e.clientY - startY;
      startX = null;
      if (Math.abs(dx) < SWIPE_MIN_PX || Math.abs(dx) < Math.abs(dy)) return;
      show(dx < 0 ? current + 1 : current - 1);
    });
    deck.addEventListener("pointercancel", function () {
      startX = null;
    });
  }

  // WRAP-034: the first-time loading screen. HTMX puts the cards in a hidden box after the wait.
  // Then the button shows, and a tap opens them.
  var LINE_MS = 1800;
  var FADE_MS = 350;
  var LINES = [
    "cutting the paper…",
    "finding the end of the tape…",
    "counting your new friends…",
    "folding the corners…",
    "untangling the ribbon…",
    "replaying the high fives…",
    "picking the perfect bow…",
    "writing your name tag…",
    "sneaking in some confetti…",
  ];

  function load(screen) {
    var cards = document.querySelector("[data-wrapped-cards]");
    var line = screen.querySelector("[data-wrapped-line]");
    var open = screen.querySelector("[data-wrapped-open]");
    var n = Math.floor(Math.random() * LINES.length);
    line.textContent = LINES[n];
    var timer = setInterval(function () {
      line.classList.add("is-changing");
      setTimeout(function () {
        n = (n + 1) % LINES.length;
        line.textContent = LINES[n];
        line.classList.remove("is-changing");
      }, FADE_MS);
    }, LINE_MS);

    cards.addEventListener("htmx:afterSwap", function () {
      if (!cards.querySelector("[data-wrapped]")) return; // an error, so HTMX asks again
      clearInterval(timer);
      screen.classList.add("is-ready");
      open.hidden = false;
      open.focus({ preventScroll: true });
    });
    open.addEventListener("click", function () {
      screen.remove();
      cards.hidden = false;
      wire(cards.querySelector("[data-wrapped]"));
    });
  }

  var root = document.querySelector("[data-wrapped]");
  if (root) wire(root);
  var loading = document.querySelector("[data-wrapped-loading]");
  if (loading) load(loading);
})();
