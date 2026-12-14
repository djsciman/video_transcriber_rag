"""One leave/slide script for Accept, Curate, and the catalog window."""

LEAVE_SCRIPT = """
(function () {
  document.documentElement.classList.add("js");
  var opener = (window.location.hash || "").slice(1);
  var openerRow = opener ? document.getElementById(opener) : null;
  if (openerRow && openerRow.focus) openerRow.focus();
  var banner = document.querySelector(".queue-banner");
  if (banner) window.setTimeout(function () { banner.remove(); }, 4000);
  function pickBoxes() {
    return Array.prototype.slice.call(document.querySelectorAll('input.queue-check[name="pick"]'));
  }
  var lastPick = -1;
  var grids = [];
  function refreshSelect() {
    var any = false;
    pickBoxes().forEach(function (box) {
      if (box.checked) any = true;
    });
    Array.prototype.forEach.call(document.querySelectorAll(".queue-row"), function (row) {
      var box = boxFor(row);
      var on = !!(box && box.checked);
      row.classList.toggle("is-selected", on);
    });
    Array.prototype.forEach.call(document.querySelectorAll(".edit-selected"), function (button) {
      button.hidden = !any;
    });
  }
  function syncFormPicks() {
    var form = document.getElementById("queue-edit");
    if (!form) return;
    Array.prototype.forEach.call(form.querySelectorAll('input[name="pick"][type="hidden"]'), function (el) {
      el.parentNode.removeChild(el);
    });
    pickBoxes().forEach(function (box) {
      if (!box.checked) return;
      if (box.form === form) return;
      var extra = document.createElement("input");
      extra.type = "hidden";
      extra.name = "pick";
      extra.value = box.value;
      form.appendChild(extra);
    });
  }
  function boxFor(row) {
    var box = row.querySelector('input.queue-check[name="pick"]');
    if (box) return box;
    var pick = row.getAttribute("data-pick");
    if (!pick) return null;
    var found = null;
    pickBoxes().forEach(function (item) {
      if (item.value === pick) found = item;
    });
    return found;
  }
  function listRows() {
    var painted = document.querySelectorAll(".queue-grid .vg-tr.queue-row");
    if (painted.length) return Array.prototype.slice.call(painted);
    return Array.prototype.slice.call(document.querySelectorAll("table.queue-table .queue-row"));
  }
  function selectRange(rows, from, to, additive) {
    var start = Math.min(from, to);
    var end = Math.max(from, to);
    if (!additive) {
      pickBoxes().forEach(function (item) { item.checked = false; });
    }
    for (var i = start; i <= end; i += 1) {
      var rangeBox = rows[i] && boxFor(rows[i]);
      if (rangeBox) rangeBox.checked = true;
    }
  }
  function applyGridSelection() {
    var selected = {};
    pickBoxes().forEach(function (box) {
      if (box.checked) selected[box.value] = true;
    });
    grids.forEach(function (grid) {
      if (!grid.state || !grid.state.selected) return;
      grid.state.selected.clear();
      (grid.data || []).forEach(function (row) {
        if (row._pick && selected[row._pick]) grid.state.selected.add(row.__vgid);
      });
      if (!grid.tbodyEl) return;
      grid.tbodyEl.querySelectorAll(".vg-tr").forEach(function (tr) {
        var row = grid.rowById && grid.rowById.get(Number(tr.dataset.rowid));
        var on = !!(row && grid.state.selected.has(row.__vgid));
        tr.classList.toggle("is-selected", on);
        var cb = tr.querySelector(".vg-select-row");
        if (cb) cb.checked = on;
      });
      if (typeof grid._updateHeaderSelectionToggle === "function") grid._updateHeaderSelectionToggle();
    });
  }
  document.addEventListener("click", function (event) {
    if (event.target.closest(".vg-th, .vg-toolbar, .vg-cols, .vg-pager, .vg-resize-handle")) return;
    var row = event.target.closest(".queue-row");
    if (!row) row = event.target.closest(".vg-tr");
    if (!row) return;
    if (event.target.closest("a") && !event.target.closest(".queue-pick")) return;
    var box = boxFor(row);
    if (!box) return;
    if (event.target.closest(".queue-check") || event.target.closest(".vg-select-row")) {
      lastPick = listRows().indexOf(row);
      refreshSelect();
      syncFormPicks();
      applyGridSelection();
      return;
    }
    event.preventDefault();
    var rows = listRows();
    var index = rows.indexOf(row);
    if (index < 0) index = rows.findIndex(function (item) { return item.getAttribute("data-pick") === box.value; });
    if (event.shiftKey && lastPick >= 0) {
      selectRange(rows, lastPick, index, event.ctrlKey || event.metaKey);
    } else if (event.ctrlKey || event.metaKey) {
      box.checked = !box.checked;
      lastPick = index;
    } else {
      pickBoxes().forEach(function (item) { item.checked = item === box; });
      box.checked = true;
      lastPick = index;
    }
    refreshSelect();
    syncFormPicks();
    applyGridSelection();
  });
  Array.prototype.forEach.call(document.querySelectorAll("ul.queue, ul.authored, table.queue-table"), function (list) {
    list.addEventListener("keydown", function (event) {
      var items = Array.prototype.slice.call(list.querySelectorAll(".queue-pick"));
      var index = items.indexOf(document.activeElement);
      if (index < 0) return;
      if (event.key === " " || event.key === "Enter") {
        event.preventDefault();
        items[index].click();
        return;
      }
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
  function persistColumns(fields) {
    var body = new URLSearchParams();
    fields.forEach(function (field) {
      if (!field || field.charAt(0) === "_") return;
      body.append("queue_column", field);
    });
    if (!body.has("queue_column")) return;
    body.append("return_to", window.location.pathname + window.location.search);
    fetch("/settings", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
      redirect: "manual"
    });
  }
  function recordsFrom(table) {
    var fields = [];
    table.querySelectorAll("thead th").forEach(function (th, index) {
      fields.push({
        field: th.getAttribute("data-field") || ("c" + index),
        title: (th.querySelector("a") ? th.querySelector("a").textContent : th.textContent).trim()
      });
    });
    var records = [];
    table.querySelectorAll("tbody tr").forEach(function (tr) {
      if (tr.classList.contains("queue-empty")) return;
      if (!tr.querySelector("td")) return;
      var rec = { _pick: tr.getAttribute("data-pick") || "" };
      tr.querySelectorAll("td").forEach(function (td, index) {
        var key = td.getAttribute("data-field") || (fields[index] && fields[index].field) || ("c" + index);
        rec[key] = td.innerHTML;
      });
      records.push(rec);
    });
    return { fields: fields, records: records };
  }
  function vgColumns(fields) {
    return fields.filter(function (item) {
      return item.field && item.field.charAt(0) !== "_";
    }).map(function (item) {
      return { key: item.field, label: item.title, type: "html", sortable: true };
    });
  }
  function decorateQueueRows(grid) {
    if (!grid.tbodyEl) return;
    grid.tbodyEl.querySelectorAll(".vg-tr").forEach(function (tr) {
      var row = grid.rowById && grid.rowById.get(Number(tr.dataset.rowid));
      if (!row) return;
      tr.classList.add("queue-row");
      if (row._pick) tr.setAttribute("data-pick", row._pick);
      tr.classList.toggle("is-selected", !!(grid.state && grid.state.selected.has(row.__vgid)));
    });
  }
  function bindColumnReorder(grid) {
    var origin = null;
    var suppressSort = false;
    if (!grid.theadEl) return;
    grid.theadEl.addEventListener("click", function (event) {
      if (!suppressSort) return;
      event.stopImmediatePropagation();
      suppressSort = false;
    }, true);
    grid.theadEl.addEventListener("mousedown", function (event) {
      var th = event.target.closest(".vg-th");
      if (!th || !th.dataset.key) return;
      if (event.target.closest(".vg-resize-handle")) return;
      origin = { key: th.dataset.key, x: event.clientX, dragged: false };
      function move(ev) {
        if (!origin) return;
        if (Math.abs(ev.clientX - origin.x) > 6) origin.dragged = true;
      }
      function up(ev) {
        document.removeEventListener("mousemove", move);
        document.removeEventListener("mouseup", up);
        if (!origin) return;
        if (origin.dragged) {
          suppressSort = true;
          var under = document.elementFromPoint(ev.clientX, ev.clientY);
          var dest = under && under.closest && under.closest(".vg-th");
          if (dest && dest.dataset.key && dest.dataset.key !== origin.key) {
            var cols = grid.columns.slice();
            var from = cols.findIndex(function (col) { return col.key === origin.key; });
            var to = cols.findIndex(function (col) { return col.key === dest.dataset.key; });
            if (from >= 0 && to >= 0) {
              var moved = cols.splice(from, 1)[0];
              cols.splice(to, 0, moved);
              grid.setColumns(cols);
              persistColumns(cols.map(function (col) { return col.key; }));
            }
          }
        }
        origin = null;
      }
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
    });
  }
  function mountQueueGrid(el) {
    if (el.dataset.gridReady === "1") return;
    if (!el.querySelector("tbody .queue-row")) return;
    el.dataset.gridReady = "1";
    var parsed = recordsFrom(el);
    var holder = document.createElement("div");
    holder.className = "queue-grid";
    el.parentNode.insertBefore(holder, el);
    el.hidden = true;
    var grid = new VanillaGrid(holder, {
      data: parsed.records,
      columns: vgColumns(parsed.fields),
      selectable: true,
      pagination: false,
      sortable: true,
      resizableColumns: true,
      filterable: false,
      styleControls: false,
      contextMenu: false,
      theme: "midnight",
      density: "compact",
      columnsMenu: { location: "toolbar", label: "Columns", showSelectAll: true },
      exporting: { enabled: true, formats: ["csv"], scope: "all", filename: "queue" },
      i18n: { export: { button: "Export CSV", csv: "CSV" } },
      onSelectionChange: function (rows) {
        var selected = {};
        rows.forEach(function (row) {
          if (row && row._pick) selected[row._pick] = true;
        });
        pickBoxes().forEach(function (box) {
          box.checked = !!selected[box.value];
        });
        syncFormPicks();
        refreshSelect();
        applyGridSelection();
      },
      onColumnsVisibilityChange: function (hidden) {
        persistColumns(grid.columns.map(function (col) { return col.key; }).filter(function (key) {
          return !hidden.has(key);
        }));
      }
    });
    var renderBody = grid._renderBody.bind(grid);
    grid._renderBody = function () {
      renderBody();
      decorateQueueRows(grid);
    };
    decorateQueueRows(grid);
    bindColumnReorder(grid);
    grids.push(grid);
  }
  function mountHitGrid(el) {
    if (el.dataset.gridReady === "1") return;
    if (!el.querySelector("tbody td")) return;
    el.dataset.gridReady = "1";
    var parsed = recordsFrom(el);
    if (!parsed.records.length) return;
    var holder = document.createElement("div");
    holder.className = "hit-grid";
    el.parentNode.insertBefore(holder, el);
    el.hidden = true;
    el.querySelectorAll("input, button, select, textarea").forEach(function (node) {
      node.disabled = true;
    });
    new VanillaGrid(holder, {
      data: parsed.records,
      columns: vgColumns(parsed.fields),
      selectable: false,
      pagination: false,
      sortable: true,
      resizableColumns: true,
      filterable: false,
      styleControls: false,
      contextMenu: false,
      columnsMenu: false,
      theme: "midnight",
      density: "compact",
      exporting: { enabled: false }
    });
  }
  function mountGrids() {
    if (typeof VanillaGrid === "undefined") return;
    Array.prototype.forEach.call(document.querySelectorAll("table.queue-table"), mountQueueGrid);
    Array.prototype.forEach.call(document.querySelectorAll("table.hit-table"), mountHitGrid);
  }
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-export-csv]");
    if (!button) return;
    event.preventDefault();
    var table = grids[0];
    if (table && table.downloadCSV) table.downloadCSV("queue");
  });
  document.body.addEventListener("htmx:afterSwap", function () {
    grids = [];
    mountGrids();
    refreshSelect();
    applyGridSelection();
  });
  function fieldState(form) {
    var data = new FormData(form);
    var parts = [];
    data.forEach(function (value, key) {
      if (key === "action") return;
      parts.push(key + "\\n" + value);
    });
    parts.sort();
    return parts.join("\\n");
  }
  function bindSitting() {
    var form = document.querySelector(".sitting");
    if (!form || form.getAttribute("data-bound") === "1") return;
    form.setAttribute("data-bound", "1");
    var clean = fieldState(form);
    function unsaved() {
      return fieldState(form) !== clean;
    }
    function confirmLeave() {
      if (!unsaved()) return true;
      return window.confirm("You have unsaved changes. If you leave, those changes will be lost. Leave anyway?");
    }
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
    function goBack() {
      var back = form.querySelector('button[name="action"][value="back"]');
      if (back && form.requestSubmit) {
        form.requestSubmit(back);
        return;
      }
      var href = form.getAttribute("data-return");
      if (!href) return;
      leaveThen(function () { window.location.assign(href); });
    }
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      if (!form.getAttribute("data-return") && !form.querySelector('button[name="action"][value="back"]')) return;
      event.preventDefault();
      goBack();
    });
    document.addEventListener("click", function (event) {
      var panel = document.querySelector(".detail-window.is-open, .detail-window.is-settled");
      if (!panel) return;
      if (event.target.closest(".detail-window")) return;
      if (event.target.closest(".job-tabs") || event.target.closest(".settings-button") || event.target.closest("#settings-panel")) {
        if (!confirmLeave()) {
          event.preventDefault();
          event.stopPropagation();
        }
        return;
      }
      if (!form.getAttribute("data-return") && !form.querySelector('button[name="action"][value="back"]')) return;
      event.preventDefault();
      goBack();
    }, true);
    form.addEventListener("submit", function (event) {
      var submitter = event.submitter;
      if (!submitter || !submitter.hasAttribute("data-leave")) return;
      if (submitter.value === "back" && form.getAttribute("data-leaving") !== "1") {
        if (!confirmLeave()) {
          event.preventDefault();
          return;
        }
      }
      if (form.getAttribute("data-leaving") === "1" || reduced()) return;
      event.preventDefault();
      form.setAttribute("data-leaving", "1");
      leaveThen(function () { form.requestSubmit(submitter); });
    });
  }
  function start() {
    mountGrids();
    refreshSelect();
    bindSitting();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
"""
