"""Design tab inside Build: add a mark on the mental map, then read the store.

Headed browser is unavailable here; urllib is the stand-in. The graph script
on the page is the in-page seam for pan, zoom, drag, keys, and paint.
"""

from __future__ import annotations

import subprocess
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.placement import citations_for_design_mark
from coach_app.store import Citation, CuratedStore
from tests.test_ui_build_briefing import _phases
from tests.test_ui_design import _named


class _Page(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.markup = markup
        self.text_parts: list[str] = []
        self.forms: list[dict[str, object]] = []
        self.sections: dict[str, str] = {}
        self._current_form: dict[str, object] | None = None
        self._button_parts: list[str] | None = None
        self._section_id = ""
        self._section_parts: list[str] = []
        self.feed(markup)
        self._flush_section()

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "form":
            self._current_form = {
                "id": attrs.get("id", ""),
                "action": attrs.get("action", ""),
                "method": attrs.get("method", "get").lower(),
                "inputs": {},
                "button": "",
            }
        elif tag == "input" and self._current_form is not None:
            name = attrs.get("name")
            if name:
                self._current_form["inputs"][name] = attrs.get("value", "")
        elif tag == "button" and self._current_form is not None:
            self._button_parts = []
        elif tag == "section":
            self._flush_section()
            self._section_id = attrs.get("id", "")
            self._section_parts = []

    def handle_endtag(self, tag) -> None:
        if tag == "button" and self._button_parts is not None and self._current_form is not None:
            self._current_form["button"] = " ".join("".join(self._button_parts).split())
            self._button_parts = None
        elif tag == "form" and self._current_form is not None:
            self.forms.append(self._current_form)
            self._current_form = None
        elif tag == "section":
            self._flush_section()

    def handle_data(self, data) -> None:
        if self._button_parts is not None:
            self._button_parts.append(data)
        if data.strip():
            self.text_parts.append(data.strip())
            if self._section_id:
                self._section_parts.append(data.strip())

    def _flush_section(self) -> None:
        if self._section_id:
            self.sections[self._section_id] = " ".join(self._section_parts)
        self._section_id = ""
        self._section_parts = []

    @property
    def text(self) -> str:
        return " ".join(self.text_parts)


def _get(url: str) -> str:
    with urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def _post(url: str, fields: dict[str, str]) -> str:
    request = Request(
        url,
        data=urlencode(fields).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def _design_url(app: CoachApp, name: str = "Tight waist", **extra: str) -> str:
    query = {"name": name, "ruleset": "gi", "phase": "design"}
    query.update(extra)
    return app.url.rstrip("/") + "/build?" + urlencode(query)


def _open_topic(app: CoachApp, name: str = "Tight waist") -> None:
    _post(
        app.url.rstrip("/") + "/build",
        {"name": name, "ruleset": "gi"},
    )


def _submit(app: CoachApp, page: _Page, step: str, label: str) -> _Page:
    form = _form_labeled(page, step, label)
    fields = dict(form["inputs"])
    target = urljoin(app.url.rstrip("/") + "/", str(form["action"]))
    opened = _Page(_post(target, fields))
    assert _phases(opened.markup).current == "Design"
    return opened


def _form_labeled(page: _Page, step: str, label: str) -> dict[str, object]:
    for form in page.forms:
        if form["inputs"].get(step) and form["button"] == label:
            return form
    raise AssertionError(f"{step} {label}")


def _form_id(page: _Page, form_id: str) -> dict[str, object]:
    for form in page.forms:
        if form["id"] == form_id:
            return form
    raise AssertionError(form_id)


def _mark_keys(session):
    return {(mark.kind, mark.target) for mark in session.marks}


def _graph_script(markup: str) -> str:
    start = markup.find('<script id="design-graph">')
    if start < 0:
        raise AssertionError("design graph script is missing")
    start = markup.find(">", start) + 1
    end = markup.find("</script>", start)
    return markup[start:end]


def test_add_walk_places_a_named_move_on_the_build_design_map(tmp_path):
    """Family through named move replaces the type mark, and the store keeps the map."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        page = _Page(_get(_design_url(app)))
        assert _phases(page.markup).current == "Design"
        assert "Family" in page.sections.get("add-walk", "")
        assert "Propose" not in page.markup
        assert "Convert" not in page.markup

        page = _submit(app, page, "family", "guard")
        assert "Position" in page.sections.get("add-walk", "")
        page = _submit(app, page, "position", "Half guard")
        assert "Occupancy" in page.sections.get("add-walk", "")
        labels = {
            form["button"]
            for form in page.forms
            if "occupancy" in form["inputs"]
        }
        assert labels == {"bottom", "top"}
        page = _submit(app, page, "occupancy", "bottom")
        type_labels = {
            form["button"]
            for form in page.forms
            if "type" in form["inputs"]
        }
        assert "Sweep" in type_labels
        assert "Escape" not in type_labels
        assert "Pass" not in type_labels
        page = _submit(app, page, "type", "Sweep")
        held = app.store.design_session("Tight waist", "gi")
        assert ("type", "sweep") in _mark_keys(held)
        assert ("occupancy", "bottom") in _mark_keys(held)
        page = _submit(app, page, "end", "Side control")
        assert "Old school sweep" in {
            form["button"]
            for form in page.forms
            if "named move" in form["inputs"]
        }
        assert "Knee slice pass" not in {
            form["button"]
            for form in page.forms
            if "named move" in form["inputs"]
        }
        page = _submit(app, page, "named move", "Old school sweep")
        assert "Old school sweep" in page.sections.get("marks", "")
        assert "Sweep" not in {
            form["button"] for form in page.forms if form["inputs"].get("action") == "edit"
        }

    store = CuratedStore.open(tmp_path)
    session = store.design_session("Tight waist", "gi")
    old_school = _named(store, "Old school sweep")
    keys = _mark_keys(session)
    assert ("named move", old_school.id) in keys
    assert ("type", "sweep") not in keys
    assert ("occupancy", "bottom") in keys
    assert session.topic_name == "Tight waist"
    assert session.topic_ruleset == "gi"
    assert store.classes() == ()
    assert store.lessons() == ()
    assert "class card" not in page.text.casefold()
    assert "pack" not in page.text.casefold()


def _walk_old_school(app: CoachApp) -> _Page:
    page = _Page(_get(_design_url(app)))
    page = _submit(app, page, "family", "guard")
    page = _submit(app, page, "position", "Half guard")
    page = _submit(app, page, "occupancy", "bottom")
    page = _submit(app, page, "type", "Sweep")
    page = _submit(app, page, "end", "Side control")
    return _submit(app, page, "named move", "Old school sweep")


def _post_form(app: CoachApp, page: _Page, form: dict[str, object]) -> _Page:
    target = urljoin(app.url.rstrip("/") + "/", str(form["action"]))
    opened = _Page(_post(target, dict(form["inputs"])))
    assert _phases(opened.markup).current == "Design"
    return opened


def test_family_limits_occupancy_and_type_and_a_submission_skips_end(tmp_path):
    """Standing offers neutral and takedown. A submission does not ask for an end."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        page = _Page(_get(_design_url(app)))
        page = _submit(app, page, "family", "standing")
        page = _submit(app, page, "position", "Standing")
        occupancies = {
            form["button"] for form in page.forms if "occupancy" in form["inputs"]
        }
        assert occupancies == {"neutral"}
        page = _submit(app, page, "occupancy", "neutral")
        types = {form["button"] for form in page.forms if "type" in form["inputs"]}
        assert "Takedown" in types
        assert "Sweep" not in types
        assert "Pass" not in types

        _open_topic(app, "Armbar")
        fresh = _Page(_get(_design_url(app, "Armbar")))
        guard = _submit(app, fresh, "family", "guard")
        closed = _submit(app, guard, "position", "Closed guard")
        bottom = _submit(app, closed, "occupancy", "bottom")
        submitted = _submit(app, bottom, "type", "Submission")
        assert "Named move" in submitted.sections.get("add-walk", "")
        assert "End position" not in submitted.sections.get("add-walk", "")
        assert "Armbar from closed guard" in {
            form["button"]
            for form in submitted.forms
            if "named move" in form["inputs"]
        }


def test_edit_lists_linked_citations_and_leave_or_delete_keeps_the_map(tmp_path):
    """Left-click edits, Esc leaves, right-click deletes. Uncategorized stays off."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        old_school = _named(app.store, "Old school sweep")
        linked = app.store.put_citation(
            Citation(movement="Danaher old school", named_move_id=old_school.id)
        )
        loose = app.store.put_citation(Citation(movement="Uncategorized old school"))
        page = _walk_old_school(app)
        session = app.store.design_session("Tight waist", "gi")
        mark = next(item for item in session.marks if item.kind == "named move")
        edited = _post_form(app, page, _form_id(page, f"edit-{mark.id}"))
        assert "Danaher old school" in edited.sections.get("edit-mark", "")
        assert "Uncategorized old school" not in edited.markup
        assert linked.movement in edited.markup
        assert "Propose" not in edited.markup
        assert "Convert" not in edited.markup
        chosen = _post_form(app, edited, _form_id(edited, f"citation-{linked.id}"))
        held = app.store.design_session("Tight waist", "gi")
        assert (old_school.id, linked.id) in held.chosen_citations
        assert citations_for_design_mark(app.store, old_school.id) == (linked,)
        refused = _post_form(
            app,
            chosen,
            {
                "action": "/build",
                "inputs": {
                    "name": "Tight waist",
                    "ruleset": "gi",
                    "phase": "design",
                    "action": "citation",
                    "mark_id": mark.id,
                    "citation_id": loose.id,
                },
            },
        )
        assert (old_school.id, loose.id) not in app.store.design_session(
            "Tight waist", "gi"
        ).chosen_citations
        left = _post_form(app, refused, _form_id(refused, "leave-edit"))
        assert "edit-mark" not in left.sections
        assert f'data-mark="{mark.id}"' in left.markup
        assert "autofocus" in left.markup
        assert app.store.design_session("Tight waist", "gi").selected_id == ""
        assert ("named move", old_school.id) in _mark_keys(
            app.store.design_session("Tight waist", "gi")
        )
        deleted = _post_form(app, left, _form_id(left, f"delete-{mark.id}"))
        assert "Old school sweep" not in deleted.sections.get("marks", "")

    store = CuratedStore.open(tmp_path)
    session = store.design_session("Tight waist", "gi")
    assert ("named move", old_school.id) not in _mark_keys(session)
    assert ("occupancy", "bottom") in _mark_keys(session)
    assert store.citation(linked.id).named_move_id == old_school.id
    assert store.citation(loose.id).named_move_id == ""
    assert store.classes() == ()
    assert store.lessons() == ()


def test_static_graph_follows_the_pointer_and_paints_fifty_marks(tmp_path):
    """Pan, zoom, recenter, arrows, and Esc are in-page. Paint of 50 marks stays under 16 ms."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        page = _Page(_get(_design_url(app)))
    script = _graph_script(page.markup)
    assert "Zoom −" in page.markup
    assert "Zoom +" in page.markup
    assert "Recenter" in page.markup
    assert 'aria-label="Mental map"' in page.markup
    assert "prefers-reduced-motion: reduce" in page.markup
    assert "requestAnimationFrame" not in script
    assert "setInterval" not in script
    assert "setTimeout" not in script
    body = r"""
let ticks = 0;
globalThis.requestAnimationFrame = () => { ticks += 1; };
globalThis.setInterval = () => { ticks += 1; };
globalThis.setTimeout = () => { ticks += 1; };

function makeSvg() {
  const doc = {
    createElementNS(ns, name) {
      const node = {
        name: name,
        attrs: {},
        children: [],
        text: "",
        parentNode: null,
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
        appendChild(child) { child.parentNode = this; this.children.push(child); return child; },
        removeChild(child) {
          this.children = this.children.filter((item) => item !== child);
          child.parentNode = null;
        },
        get firstChild() { return this.children[0] || null; },
        set textContent(value) { this.text = String(value); },
        get textContent() { return this.text; },
      };
      node.ownerDocument = doc;
      return node;
    },
  };
  const svg = doc.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.ownerDocument = doc;
  return svg;
}

function dump(svg) {
  return JSON.stringify(svg.children.map((g) => [
    g.attrs["data-mark"],
    g.children[0].attrs.cx,
    g.children[0].attrs.cy,
    g.children[1].text,
  ]));
}

const marks = [];
for (let i = 0; i < 50; i += 1) {
  marks.push({
    id: String(i + 1),
    kind: i % 2 === 0 ? "occupancy" : "named move",
    x: 15 + i,
    y: 25 + i * 2,
    label: "Mark " + i,
  });
}
const before = JSON.stringify(marks.map((mark) => [mark.x, mark.y, mark.label]));
const svg = makeSvg();
DesignGraph.paintGraph(svg, marks);
const samples = [];
for (let n = 0; n < 5; n += 1) {
  const t0 = performance.now();
  DesignGraph.paintGraph(svg, marks);
  samples.push(performance.now() - t0);
}
samples.sort((a, b) => a - b);
const median = samples[2];
if (!(median < 16)) {
  console.error("median " + median);
  process.exit(1);
}
if (svg.children.length !== 50) process.exit(1);
const after = JSON.stringify(marks.map((mark) => [mark.x, mark.y, mark.label]));
if (before !== after) process.exit(1);
if (svg.children[0].children[0].attrs.cx !== "15") process.exit(1);
if (svg.children[0].children[0].attrs.cy !== "25") process.exit(1);
if (svg.children[49].children[0].attrs.cx !== "64") process.exit(1);
if (svg.children[49].children[0].attrs.cy !== "123") process.exit(1);
const reduced = dump(DesignGraph.showGraph(makeSvg(), marks, true));
const plain = dump(DesignGraph.showGraph(makeSvg(), marks, false));
if (reduced !== plain) process.exit(1);

const placed = DesignGraph.dragToPointer(
  { id: "1", kind: "named move", label: "Old school sweep", x: 0, y: 0 },
  { x: 12, y: 34 }
);
if (placed.x !== 12 || placed.y !== 34) process.exit(1);
const pan = DesignGraph.panToPointer(
  { panX: 4, panY: 8, pointerX: 10, pointerY: 10 },
  { x: 16, y: 13 }
);
if (pan.x !== 10 || pan.y !== 11) process.exit(1);
if (DesignGraph.zoomStep(1, 1) !== 1.15) process.exit(1);
if (DesignGraph.zoomStep(1, -1) !== 0.85) process.exit(1);
if (DesignGraph.zoomStep(0.5, -1) !== 0.5) process.exit(1);
if (DesignGraph.zoomStep(2.5, 1) !== 2.5) process.exit(1);
const home = DesignGraph.recenterView();
if (home.panX !== 0 || home.panY !== 0 || home.zoom !== 1) process.exit(1);
const point = DesignGraph.worldPoint(30, 46, { panX: 10, panY: 6, zoom: 2 });
if (point.x !== 10 || point.y !== 20) process.exit(1);
if (DesignGraph.neighbor(["a", "b", "c"], "b", "ArrowRight") !== "c") process.exit(1);
if (DesignGraph.neighbor(["a", "b", "c"], "b", "ArrowLeft") !== "a") process.exit(1);
if (DesignGraph.neighbor(["a", "b", "c"], "b", "ArrowDown") !== "c") process.exit(1);
if (DesignGraph.neighbor(["a", "b", "c"], "b", "ArrowUp") !== "a") process.exit(1);
if (DesignGraph.neighbor(["a", "b", "c"], "c", "ArrowRight") !== "a") process.exit(1);
const leave = DesignGraph.onMapKey(
  { key: "Escape" },
  { selected: "4", focus: "4", markIds: ["1", "4"] }
);
if (leave.type !== "leave" || leave.markId !== "4") process.exit(1);
const next = DesignGraph.onMapKey(
  { key: "ArrowRight" },
  { selected: "", focus: "1", markIds: ["1", "4"] }
);
if (next.type !== "focus" || next.markId !== "4") process.exit(1);

const nodes = {};
let fakeDoc;
function makeNode(id) {
  const node = {
    id: id || "",
    attrs: {},
    children: [],
    listeners: {},
    parentNode: null,
    textContent: "",
    submitted: false,
    focused: false,
    classList: { add() {}, remove() {} },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    appendChild(child) { child.parentNode = this; this.children.push(child); return child; },
    removeChild(child) {
      this.children = this.children.filter((item) => item !== child);
      child.parentNode = null;
    },
    get firstChild() { return this.children[0] || null; },
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
    querySelector(sel) {
      if (sel === "#world") return this.children.find((child) => child.id === "world") || null;
      return null;
    },
    querySelectorAll() {
      const found = [];
      const walk = (current) => {
        if (current.getAttribute && current.getAttribute("data-mark")) found.push(current);
        (current.children || []).forEach(walk);
      };
      walk(this);
      return found;
    },
    focus() { this.focused = true; },
    submit() { this.submitted = true; },
  };
  node.ownerDocument = fakeDoc;
  if (id) nodes[id] = node;
  return node;
}
fakeDoc = {
  defaultView: { matchMedia() { return { matches: false }; } },
  getElementById(id) { return nodes[id] || null; },
  createElementNS() { return makeNode(""); },
};
const host = makeNode("map-host");
const svgNode = makeNode("design-map");
const world = makeNode("world");
const raw = makeNode("design-state");
raw.textContent = JSON.stringify({
  marks: [
    { id: "1", kind: "occupancy", label: "Half guard · bottom", x: 80, y: 80 },
    { id: "2", kind: "named move", label: "Old school sweep", x: 180, y: 80 },
  ],
  selected_id: "2",
  focus: "",
});
svgNode.appendChild(world);
host.appendChild(svgNode);
makeNode("edit-2").submit = function () { this.submitted = true; };
nodes["edit-2"].submitted = false;
makeNode("delete-2");
makeNode("leave-edit");
makeNode("zoom-in");
makeNode("zoom-out");
makeNode("recenter");
DesignGraph.mount(fakeDoc);
const painted = world.children[0];
if (!painted || painted.getAttribute("data-mark") !== "1") process.exit(1);
if (painted.children[0].attrs.cx !== "80" || painted.children[0].attrs.cy !== "80") process.exit(1);
host.listeners.click[0]({ target: world.children[1] });
if (!nodes["edit-2"].submitted) process.exit(1);
host.listeners.contextmenu[0]({ target: world.children[1], preventDefault() {} });
if (!nodes["delete-2"].submitted) process.exit(1);
svgNode.listeners.pointerdown[0]({ button: 0, target: world.children[1], clientX: 0, clientY: 0 });
svgNode.listeners.pointermove[0]({ target: world.children[1], clientX: 12, clientY: 34 });
if (world.children[1].children[0].attrs.cx !== "12") process.exit(1);
if (world.children[1].children[0].attrs.cy !== "34") process.exit(1);
svgNode.listeners.pointerup[0]({});
svgNode.listeners.pointerdown[0]({ button: 2, target: svgNode, clientX: 3, clientY: 4 });
svgNode.listeners.pointermove[0]({ target: svgNode, clientX: 9, clientY: 13 });
const transform = world.attrs.transform;
if (transform !== "translate(6 9) scale(1)") process.exit(1);
nodes["zoom-in"].listeners.click[0]();
if (world.attrs.transform !== "translate(6 9) scale(1.15)") process.exit(1);
nodes["recenter"].listeners.click[0]();
if (world.attrs.transform !== "translate(0 0) scale(1)") process.exit(1);
host.listeners.keydown[0]({ key: "Escape", preventDefault() {} });
if (!nodes["leave-edit"].submitted) process.exit(1);
host.listeners.keydown[0]({ key: "ArrowRight", preventDefault() {} });
const focused = host.querySelectorAll().find((node) => node.focused);
if (!focused || focused.getAttribute("data-mark") !== "2") process.exit(1);
if (ticks !== 0) process.exit(1);
console.log("ok");
"""
    program = tmp_path / "design-graph-check.js"
    program.write_text(script + "\n" + body, encoding="utf-8")
    completed = subprocess.run(
        ["node", str(program)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert completed.returncode == 0, completed.stderr + completed.stdout
    assert "ok" in completed.stdout
