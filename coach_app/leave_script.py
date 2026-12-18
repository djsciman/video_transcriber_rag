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
  function openQueueRow(row) {
    var box = boxFor(row);
    var form = document.getElementById("queue-edit");
    if (!box || !form) return;
    pickBoxes().forEach(function (item) { item.checked = item === box; });
    box.checked = true;
    refreshSelect();
    syncFormPicks();
    applyGridSelection();
    if (form.requestSubmit) form.requestSubmit();
    else form.submit();
  }
  document.addEventListener("dblclick", function (event) {
    if (event.target.closest(".vg-th, .vg-toolbar, .vg-resize-handle")) return;
    var row = event.target.closest(".queue-grid .vg-tr.queue-row, table.queue-table tr.queue-row");
    if (!row) return;
    event.preventDefault();
    openQueueRow(row);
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
      var rec = {
        _pick: tr.getAttribute("data-pick") || "",
        _kind: tr.getAttribute("data-kind") || ""
      };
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
      if (row._kind === "technique" || row._kind === "concept") {
        tr.setAttribute("data-kind", row._kind);
      }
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
  function activeSitting() {
    return document.querySelector("form.sitting");
  }
  function sittingDirty(form) {
    if (!form || form.__coachClean == null) return false;
    return fieldState(form) !== form.__coachClean;
  }
  function confirmLeave() {
    if (!sittingDirty(activeSitting())) return true;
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
    var form = activeSitting();
    if (!form || form.getAttribute("data-leaving") === "1") return;
    if (!confirmLeave()) return;
    form.setAttribute("data-leaving", "1");
    leaveThen(closeToSheet);
  }
  var sittingKeys = false;
  function bindSitting() {
    var form = activeSitting();
    if (form && form.getAttribute("data-bound") !== "1") {
      form.setAttribute("data-bound", "1");
      form.__coachClean = fieldState(form);
      form.addEventListener("submit", function (event) {
        var submitter = event.submitter;
        if (!submitter || !submitter.hasAttribute("data-leave")) return;
        if (submitter.value === "back") {
          if (form.getAttribute("data-leaving") === "1") return;
          event.preventDefault();
          goBack();
          return;
        }
        if (form.getAttribute("data-leaving") === "1" || reduced()) return;
        event.preventDefault();
        form.setAttribute("data-leaving", "1");
        leaveThen(function () { form.requestSubmit(submitter); });
      });
    }
    if (sittingKeys) return;
    sittingKeys = true;
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var current = activeSitting();
      if (!current) return;
      if (!current.getAttribute("data-return") && !current.querySelector('button[name="action"][value="back"]')) return;
      event.preventDefault();
      goBack();
    });
    document.addEventListener("click", function (event) {
      var current = activeSitting();
      var panel = document.querySelector(".detail-window.is-open, .detail-window.is-settled");
      if (!panel || !current) return;
      if (event.target.closest(".detail-window")) return;
      if (event.target.closest(".job-tabs") || event.target.closest(".settings-button") || event.target.closest("#settings-panel")) {
        if (!confirmLeave()) {
          event.preventDefault();
          event.stopPropagation();
        }
        return;
      }
      if (!current.getAttribute("data-return") && !current.querySelector('button[name="action"][value="back"]')) return;
      event.preventDefault();
      goBack();
    }, true);
  }
  var placeKey = "coach-app-place";
  function pathKey(href) {
    try {
      var url = new URL(href, window.location.origin);
      var entries = [];
      url.searchParams.forEach(function (value, key) {
        entries.push([key, value]);
      });
      entries.sort(function (a, b) {
        if (a[0] === b[0]) return a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0;
        return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0;
      });
      var next = new URLSearchParams();
      entries.forEach(function (pair) { next.append(pair[0], pair[1]); });
      var search = next.toString();
      return url.pathname + (search ? "?" + search : "");
    } catch (err) {
      return "";
    }
  }
  function sheetPath() {
    return pathKey(window.location.href);
  }
  function pathOf(href) {
    if (!href) return "";
    return pathKey(href);
  }
  function sheetBehind() {
    if (!document.querySelector(".detail-window")) return sheetPath();
    var form = document.querySelector("form.sitting[data-return]");
    if (!form) return "";
    return pathOf(form.getAttribute("data-return") || "");
  }
  function placeBoxes() {
    var boxes = [{
      sel: "window",
      x: window.scrollX || 0,
      y: window.scrollY || window.pageYOffset || 0
    }];
    [".queue-grid", ".hit-grid", "ul.queue.rows", ".hop-values"].forEach(function (sel) {
      Array.prototype.forEach.call(document.querySelectorAll(sel), function (el, index) {
        if (el.closest && el.closest(".detail-window")) return;
        boxes.push({
          sel: sel,
          index: index,
          x: el.scrollLeft || 0,
          y: el.scrollTop || 0
        });
      });
    });
    return boxes;
  }
  function savePlace() {
    if (document.querySelector(".detail-window")) return;
    try {
      sessionStorage.setItem(placeKey, JSON.stringify({
        url: sheetPath(),
        boxes: placeBoxes()
      }));
    } catch (err) {}
  }
  function restorePlace() {
    var raw;
    try { raw = sessionStorage.getItem(placeKey); } catch (err) { return; }
    if (!raw) return;
    var payload;
    try { payload = JSON.parse(raw); } catch (err) { return; }
    if (!payload || payload.url !== sheetBehind()) return;
    (payload.boxes || []).forEach(function (box) {
      if (!box) return;
      if (box.sel === "window") {
        window.scrollTo(box.x || 0, box.y || 0);
        return;
      }
      var nodes = document.querySelectorAll(box.sel);
      var el = nodes[box.index || 0];
      if (!el || (el.closest && el.closest(".detail-window"))) return;
      el.scrollLeft = box.x || 0;
      el.scrollTop = box.y || 0;
    });
    pinWindow();
  }
  function pinWindow() {
    var panel = document.querySelector(".detail-window");
    var frame = panel && panel.closest(".accept-frame");
    if (!panel || !frame) return;
    var frameRect = frame.getBoundingClientRect();
    var header = document.querySelector("header");
    var headerBottom = header ? header.getBoundingClientRect().bottom : 0;
    var top = Math.max(frameRect.top, headerBottom, 0);
    panel.style.position = "fixed";
    panel.style.top = top + "px";
    panel.style.right = Math.max(window.innerWidth - frameRect.right, 0) + "px";
    panel.style.bottom = "0px";
    panel.style.left = "auto";
    panel.style.height = "auto";
  }
  function closeToSheet() {
    var form = document.querySelector("form.sitting[data-return]");
    var ret = form ? (form.getAttribute("data-return") || "") : "";
    var depth = 0;
    var sheet = "";
    try {
      depth = Number(sessionStorage.getItem("coach-app-sheet-depth") || "0");
      sheet = sessionStorage.getItem("coach-app-sheet-url") || "";
    } catch (err) {}
    var retPath = pathOf(ret);
    if (depth >= 1 && sheet && retPath && sheet === retPath && window.history.length > depth) {
      try { sessionStorage.setItem("coach-app-sheet-depth", "0"); } catch (err) {}
      window.history.go(-depth);
      return;
    }
    var target = retPath || ret;
    if (target) {
      window.location.assign(target);
      return;
    }
    var back = document.querySelector('form.sitting button[name="action"][value="back"]');
    if (back && back.form && back.form.requestSubmit) back.form.requestSubmit(back);
  }
  function rememberSheet() {
    if (window.__coachSheetCounted) return;
    var panel = document.querySelector(".detail-window");
    var nav = performance.getEntriesByType("navigation")[0];
    var kind = nav ? nav.type : "navigate";
    try {
      if (!panel) {
        sessionStorage.setItem("coach-app-sheet-url", sheetPath());
        sessionStorage.setItem("coach-app-sheet-depth", "0");
        sessionStorage.removeItem("coach-app-sheet-armed");
        return;
      }
      if (kind !== "navigate") return;
      window.__coachSheetCounted = true;
      var armed = sessionStorage.getItem("coach-app-sheet-armed") === "1";
      var depth = Number(sessionStorage.getItem("coach-app-sheet-depth") || "0");
      if (armed || depth >= 1) {
        sessionStorage.setItem("coach-app-sheet-depth", String(depth + 1));
      }
      sessionStorage.removeItem("coach-app-sheet-armed");
    } catch (err) {}
  }
  function armSheet(href) {
    if (document.querySelector(".detail-window")) return;
    var text = href || "";
    if (text.indexOf("editor=") < 0 && text.indexOf("pick=") < 0) return;
    try { sessionStorage.setItem("coach-app-sheet-armed", "1"); } catch (err) {}
    savePlace();
  }
  function reenableFindFields() {
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-coach-reenable='1']"),
      function (input) {
        input.disabled = false;
        delete input.dataset.coachReenable;
      }
    );
  }
  function scrubFindForm(form) {
    if (!form) return;
    var drawer = form.querySelector("#advanced-search");
    if (drawer && !drawer.open) {
      Array.prototype.forEach.call(
        drawer.querySelectorAll("input, select, textarea, button"),
        function (input) {
          if (input.disabled) return;
          if (input.closest("summary")) return;
          input.disabled = true;
          input.dataset.coachReenable = "1";
        }
      );
    }
    Array.prototype.forEach.call(form.querySelectorAll('input[name="hop_q"]'), function (input) {
      if (input.disabled) return;
      if (String(input.value || "").trim()) return;
      input.disabled = true;
      input.dataset.coachReenable = "1";
    });
  }
  function bindScrollLock() {
    var placeTimer = 0;
    document.addEventListener(
      "click",
      function (event) {
        var anchor = event.target.closest("a[href]");
        if (anchor) armSheet(anchor.getAttribute("href") || "");
        if (!document.querySelector(".detail-window")) savePlace();
      },
      true
    );
    document.addEventListener(
      "submit",
      function (event) {
        var form = event.target;
        if (!form || form.id !== "queue-edit") return;
        try { sessionStorage.setItem("coach-app-sheet-armed", "1"); } catch (err) {}
        savePlace();
      },
      true
    );
    document.addEventListener(
      "scroll",
      function () {
        if (document.querySelector(".detail-window")) {
          pinWindow();
          return;
        }
        window.clearTimeout(placeTimer);
        placeTimer = window.setTimeout(savePlace, 60);
      },
      true
    );
    window.addEventListener("resize", pinWindow);
    window.addEventListener("beforeunload", savePlace);
    document.body.addEventListener("htmx:beforeRequest", function (event) {
      savePlace();
      var source = event.detail && event.detail.elt;
      var form = source && source.closest ? source.closest("form.find-well") : null;
      if (!form && source && source.tagName === "FORM" && source.classList.contains("find-well")) {
        form = source;
      }
      scrubFindForm(form);
    });
    document.body.addEventListener("htmx:afterRequest", reenableFindFields);
    document.body.addEventListener("htmx:afterRequest", function (event) {
      var detail = event.detail || {};
      var xhr = detail.xhr;
      if (!xhr || xhr.status < 200 || xhr.status >= 300) return;
      var elt = detail.elt;
      if (!elt || !elt.getAttribute) return;
      var value = elt.getAttribute("value") || "";
      if (value !== "save" && value !== "save_and_accept" && value !== "update_corpus" && value !== "write_corpus") return;
      var host = elt.closest ? elt.closest("form.sitting") : null;
      if (!host) return;
      host.__coachClean = fieldState(host);
    });
    document.body.addEventListener("htmx:afterSwap", function () {
      reenableFindFields();
      mountGrids();
      bindSitting();
      restorePlace();
      window.requestAnimationFrame(restorePlace);
    });
    document.body.addEventListener("htmx:historyRestore", function () {
      window.requestAnimationFrame(restorePlace);
    });
  }
  function ensureAdvancedHidden(open) {
    var nodes = document.querySelectorAll(
      "#find-list, form.find-well, #advanced-search, form#queue-edit"
    );
    Array.prototype.forEach.call(nodes, function (host) {
      if (!host) return;
      var existing = host.querySelectorAll('input[name="advanced"]');
      if (!open) {
        Array.prototype.forEach.call(existing, function (input) {
          input.parentNode.removeChild(input);
        });
        return;
      }
      if (existing.length) {
        Array.prototype.forEach.call(existing, function (input) {
          input.value = "1";
        });
        return;
      }
      var input = document.createElement("input");
      input.type = "hidden";
      input.name = "advanced";
      input.value = "1";
      if (host.id === "find-list" || host.id === "queue-edit") {
        input.setAttribute("form", "queue-edit");
      }
      host.insertBefore(input, host.firstChild);
    });
  }
  function isQueuePath(pathname) {
    return pathname === "/accept" || pathname === "/curate" || pathname === "/";
  }
  function withAdvancedFlag(href, open) {
    try {
      var url = new URL(href, window.location.origin);
      if (!isQueuePath(url.pathname)) return href;
      if (open) url.searchParams.set("advanced", "1");
      else url.searchParams.delete("advanced");
      return url.pathname + url.search + url.hash;
    } catch (err) {
      return href;
    }
  }
  function advancedIsOpen() {
    var panel = document.getElementById("advanced-search");
    if (panel) return !!panel.open;
    try {
      return new URL(window.location.href).searchParams.get("advanced") === "1";
    } catch (err) {
      return false;
    }
  }
  function rewriteQueueLinks(open) {
    Array.prototype.forEach.call(document.querySelectorAll("a[href]"), function (anchor) {
      if (anchor.closest(".job-tabs, .job-bar, header, #settings-panel")) return;
      var href = anchor.getAttribute("href");
      if (!href || href.charAt(0) !== "/") return;
      var next = withAdvancedFlag(href, open);
      if (next !== href) anchor.setAttribute("href", next);
    });
  }
  function syncAdvancedOpen(open) {
    var url = new URL(window.location.href);
    if (open) url.searchParams.set("advanced", "1");
    else url.searchParams.delete("advanced");
    var next = url.pathname + url.search + url.hash;
    if (next !== window.location.pathname + window.location.search + window.location.hash) {
      history.replaceState(history.state, "", next);
    }
    ensureAdvancedHidden(open);
    rewriteQueueLinks(open);
  }
  function bindAdvancedSearch() {
    document.addEventListener(
      "toggle",
      function (event) {
        var panel = event.target;
        if (!panel || panel.id !== "advanced-search") return;
        syncAdvancedOpen(!!panel.open);
      },
      true
    );
    // Kind/Show/chip links are rendered before the toggle; patch href on click
    // so a just-opened drawer is not lost to a stale link.
    document.addEventListener(
      "click",
      function (event) {
        var anchor = event.target.closest("a[href]");
        if (!anchor) return;
        if (anchor.closest(".job-tabs, .job-bar, header, #settings-panel")) return;
        var href = anchor.getAttribute("href");
        if (!href || href.charAt(0) !== "/") return;
        var next = withAdvancedFlag(href, advancedIsOpen());
        if (next !== href) anchor.setAttribute("href", next);
      },
      true
    );
    document.body.addEventListener("htmx:afterSwap", function () {
      rewriteQueueLinks(advancedIsOpen());
    });
  }
  function start() {
    rememberSheet();
    bindScrollLock();
    bindAdvancedSearch();
    mountGrids();
    refreshSelect();
    bindSitting();
    restorePlace();
    pinWindow();
    window.requestAnimationFrame(function () {
      restorePlace();
      pinWindow();
    });
  }
  window.addEventListener("pageshow", function (event) {
    if (event.persisted && !document.querySelector(".detail-window")) {
      try {
        sessionStorage.setItem("coach-app-sheet-url", sheetPath());
        sessionStorage.setItem("coach-app-sheet-depth", "0");
        sessionStorage.removeItem("coach-app-sheet-armed");
      } catch (err) {}
      restorePlace();
      return;
    }
    if (event.persisted) {
      pinWindow();
      return;
    }
    rememberSheet();
    restorePlace();
    pinWindow();
  });
  window.addEventListener("load", function () {
    restorePlace();
    pinWindow();
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
"""
