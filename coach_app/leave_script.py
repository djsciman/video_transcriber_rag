"""One leave/slide script for Accept, Curate, and the catalog window."""

LEAVE_SCRIPT = """
(function () {
  var opener = (window.location.hash || "").slice(1);
  var openerRow = opener ? document.getElementById(opener) : null;
  if (openerRow && openerRow.focus) openerRow.focus();
  var banner = document.querySelector(".queue-banner");
  if (banner) window.setTimeout(function () { banner.remove(); }, 4000);
  Array.prototype.forEach.call(document.querySelectorAll("ul.queue"), function (list) {
    list.addEventListener("keydown", function (event) {
      var items = Array.prototype.slice.call(list.querySelectorAll("a"));
      var index = items.indexOf(document.activeElement);
      if (index < 0) return;
      var next = null;
      if (event.key === "ArrowDown" || event.key === "ArrowRight") {
        next = items[(index + 1) % items.length];
      } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
        next = items[(index - 1 + items.length) % items.length];
      }
      if (!next) return;
      event.preventDefault();
      next.focus();
    });
  });
  var form = document.querySelector(".sitting");
  if (!form) return;
  function reduced() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  function leaveThen(run) {
    var panel = document.querySelector(".detail-window");
    if (!panel || reduced()) {
      run();
      return;
    }
    panel.classList.remove("is-open");
    panel.classList.remove("is-settled");
    panel.classList.add("is-leaving");
    window.setTimeout(run, 220);
  }
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    var href = form.getAttribute("data-return");
    if (!href) return;
    event.preventDefault();
    leaveThen(function () { window.location.assign(href); });
  });
  form.addEventListener("submit", function (event) {
    var submitter = event.submitter;
    if (!submitter || !submitter.hasAttribute("data-leave")) return;
    if (form.getAttribute("data-leaving") === "1" || reduced()) return;
    event.preventDefault();
    form.setAttribute("data-leaving", "1");
    leaveThen(function () { form.requestSubmit(submitter); });
  });
})();
"""
