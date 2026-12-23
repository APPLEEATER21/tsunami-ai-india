/* TsunamiAI India - shared interaction layer. */
(function () {
  "use strict";

  function fmt(x) {
    return x === null || x === undefined ? "-" : x;
  }

  /* ---------- navigation ---------- */

  function initNav() {
    var toggle = document.querySelector(".nav-toggle");
    var nav = document.getElementById("site-nav");
    if (!toggle || !nav) return;

    function setOpen(open) {
      document.body.setAttribute("data-nav-open", open ? "true" : "false");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    }

    toggle.addEventListener("click", function () {
      setOpen(document.body.getAttribute("data-nav-open") !== "true");
    });

    nav.addEventListener("click", function (event) {
      if (event.target.closest("a")) setOpen(false);
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") setOpen(false);
    });

    document.addEventListener("click", function (event) {
      if (
        document.body.getAttribute("data-nav-open") === "true" &&
        !event.target.closest(".site-header")
      ) {
        setOpen(false);
      }
    });

    window.addEventListener("resize", function () {
      if (window.innerWidth > 1040) setOpen(false);
    });
  }

  /* ---------- toasts ---------- */

  function initToasts() {
    var stack = document.getElementById("toast-stack");
    if (!stack) return;

    window.tsToast = function (message, kind, timeout) {
      var el = document.createElement("div");
      el.className = "toast" + (kind ? " toast--" + kind : "");
      el.setAttribute("role", "status");
      el.textContent = message;
      stack.appendChild(el);

      requestAnimationFrame(function () {
        el.classList.add("is-visible");
      });

      var timer = window.setTimeout(remove, timeout || 4200);

      function remove() {
        window.clearTimeout(timer);
        el.classList.remove("is-visible");
        window.setTimeout(function () {
          if (el.parentNode) el.parentNode.removeChild(el);
        }, 240);
      }

      el.addEventListener("click", remove);
    };
  }

  /* ---------- auto refresh ---------- */

  function initAutoRefresh() {
    var host = document.querySelector("[data-auto-refresh]");
    if (!host) return;

    var total = parseInt(host.getAttribute("data-auto-refresh"), 10);
    if (!total || total < 5) return;

    var remaining = total;
    var label = document.querySelector("[data-refresh-label]");

    function clock(value) {
      var minutes = Math.floor(value / 60);
      var seconds = value % 60;
      return minutes + ":" + (seconds < 10 ? "0" : "") + seconds;
    }

    function render() {
      if (label) label.textContent = clock(Math.max(remaining, 0));
    }

    render();

    window.setInterval(function () {
      remaining -= 1;
      if (remaining <= 0) {
        window.location.reload();
        return;
      }
      render();
    }, 1000);

    document.querySelectorAll("[data-refresh-now]").forEach(function (button) {
      button.addEventListener("click", function () {
        window.location.reload();
      });
    });
  }

  /* ---------- table filters ---------- */

  function initFilters() {
    document.querySelectorAll("[data-filter]").forEach(function (input) {
      var table = document.querySelector(input.getAttribute("data-filter"));
      if (!table) return;

      var rows = Array.prototype.slice
        .call(table.querySelectorAll("tbody tr"))
        .filter(function (row) {
          return !row.hasAttribute("data-filter-empty");
        });

      var countSelector = input.getAttribute("data-filter-count");
      var count = countSelector ? document.querySelector(countSelector) : null;
      var empty = table.querySelector("[data-filter-empty]");

      function apply() {
        var query = input.value.trim().toLowerCase();
        var shown = 0;

        rows.forEach(function (row) {
          var match = !query || row.textContent.toLowerCase().indexOf(query) !== -1;
          row.hidden = !match;
          if (match) shown += 1;
        });

        if (empty) empty.hidden = shown !== 0;
        if (count) count.textContent = shown + " of " + rows.length;
      }

      input.addEventListener("input", apply);
      apply();
    });
  }

  /* ---------- submit once ---------- */

  function initSubmitOnce() {
    document.querySelectorAll("form[data-submit-once]").forEach(function (form) {
      form.addEventListener("submit", function () {
        var button = form.querySelector('button[type="submit"]');
        if (!button || button.disabled) return;
        button.dataset.label = button.textContent;
        button.textContent = button.getAttribute("data-working") || "Working...";
        button.disabled = true;
      });
    });

    window.addEventListener("pageshow", function () {
      document
        .querySelectorAll('form[data-submit-once] button[type="submit"]')
        .forEach(function (button) {
          if (button.dataset.label) {
            button.textContent = button.dataset.label;
            button.disabled = false;
            delete button.dataset.label;
          }
        });
    });
  }

  /* ---------- maps ---------- */

  function initMapHelpers() {
    window.tsMapPopup = function (text) {
      var el = document.createElement("div");
      el.textContent = text;
      return el;
    };

    window.tsMapReady = function (id, build) {
      var el = document.getElementById(id);
      if (!el) return null;

      if (!window.L) {
        el.classList.add("map--unavailable");
        return null;
      }

      try {
        var map = build(window.L, el);
        if (
          map &&
          typeof map.invalidateSize === "function" &&
          typeof ResizeObserver !== "undefined"
        ) {
          var frame;
          var observer = new ResizeObserver(function () {
            window.cancelAnimationFrame(frame);
            frame = window.requestAnimationFrame(function () {
              map.invalidateSize();
            });
          });
          observer.observe(el);
        }
        return map;
      } catch (error) {
        console.error("Map failed to initialise:", error);
        el.classList.add("map--unavailable");
        return null;
      }
    };
  }

  /* ---------- boot ---------- */

  function boot() {
    initNav();
    initToasts();
    initAutoRefresh();
    initFilters();
    initSubmitOnce();
  }

  /* Map pages call tsMapReady from inline scripts during parsing. */
  initMapHelpers();

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  window.fmt = fmt;
})();
