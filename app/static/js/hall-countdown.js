// GAME-028: counts the hall check-in page's countdown down every second. The server sends the
// seconds left with each new code, so the laptop's clock never matters, only how much time has
// passed since. Without JavaScript the page still shows the time left when it last loaded.
(function () {
  function label(seconds) {
    var hours = Math.floor(seconds / 3600);
    var minutes = Math.floor((seconds % 3600) / 60);
    var secs = seconds % 60;
    var two = function (n) { return (n < 10 ? "0" : "") + n; };
    return hours ? hours + ":" + two(minutes) + ":" + two(secs) : minutes + ":" + two(secs);
  }

  function start(el) {
    if (el.dataset.started) return;
    el.dataset.started = "yes";
    var end = Date.now() + Number(el.dataset.seconds) * 1000;
    (function tick() {
      if (!el.isConnected) return; // replaced by the next code
      var left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      el.textContent = label(left);
      if (left > 0) setTimeout(tick, 250);
    })();
  }

  function startAll(root) {
    root.querySelectorAll("[data-countdown]").forEach(start);
  }

  document.addEventListener("DOMContentLoaded", function () { startAll(document); });
  // htmx swaps in a new view with each code.
  document.addEventListener("htmx:load", function (event) { startAll(event.detail.elt.parentNode || document); });
})();
