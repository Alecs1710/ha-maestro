import {
  createRouter,
  createDialogs,
  fab,
  el,
  loadHaElements,
  toast,
  RIGO_STYLE,
  defineOnce,
} from "./rigo/js/index.js?v=2.0.0";

const style =
  RIGO_STYLE +
  `
:host{display:block;color:var(--primary-text-color);height:100%;overflow:auto;background:var(--primary-background-color)}
main,header{max-width:850px;margin:auto;padding:16px;display:grid;gap:16px}
header,.row-head,.tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{position:sticky;top:0;background:var(--primary-background-color);z-index:2}
h1,h2{font-weight:500;font-size:21px;margin:0 auto 0 0}
h1{font-size:24px}ha-card{display:block;padding:18px}ha-form{display:block;margin:12px 0}
.row-box{border-top:1px solid var(--divider-color);padding:12px 0}
.row-title{flex:1}.intro,.count,small{color:var(--secondary-text-color);line-height:1.55}
.chip{display:inline-block;padding:6px 12px;border-radius:20px;margin:3px;background:var(--secondary-background-color)}
button{cursor:pointer;border:none;background:none;color:var(--primary-color);font:inherit;padding:10px}
button.entry{display:flex;text-align:left;width:100%;align-items:center;justify-content:space-between;color:inherit;gap:10px}
button:hover{background:var(--secondary-background-color)}.save{background:var(--primary-color);color:var(--text-primary-color);border-radius:18px}
main{padding-bottom:112px;grid-template-columns:minmax(0,1fr)}
header{flex-wrap:nowrap}h1{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
ha-card,ha-form,ha-input{min-width:0}ha-input{width:100%}
nav,.crumbs{display:flex;align-items:center;flex-wrap:wrap;gap:2px}
nav{border-bottom:1px solid var(--divider-color)}.active{border-bottom:3px solid var(--primary-color)}
.fab{position:fixed;bottom:calc(24px + env(safe-area-inset-bottom));right:24px;z-index:2}
.list{padding:4px 16px}.entry span{flex:1;overflow-wrap:anywhere}.entry small{display:block;margin-top:4px}
button.entry{padding:18px 6px;font-size:16px;gap:16px}.entry+.entry,.child{border-top:1px solid var(--divider-color)}
.entry ha-icon:first-child{color:var(--primary-color)}.entry ha-icon:last-child{color:var(--secondary-text-color)}
.child{display:flex;align-items:center;flex-wrap:wrap}.child .entry{flex:1;min-width:min(230px,100%)}
summary{cursor:pointer;font-size:17px}ha-card h2{font-size:18px}.danger{justify-self:start}
@media(max-width:600px){main,header{padding:10px;gap:10px}main{padding-bottom:108px}ha-card{padding:14px}h1{font-size:20px}nav{justify-content:space-between;gap:0}
nav ha-button::part(base){padding-inline:4px;font-size:13px;min-width:0}
.child .entry{flex-basis:100%}.child{padding-bottom:8px}}
`;
const button = (text, onclick, cls) =>
  el("ha-button", {
    text,
    onclick,
    class: cls,
    appearance: cls === "save" ? "filled" : "plain",
    variant: cls === "danger" ? "danger" : "brand",
  });
const choices = (options) => ({ select: { multiple: true, mode: "dropdown", options } });
export class MaestroPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.drafts = new Map();
    const root = this.shadowRoot,
      key = "maestro";
    this.dialogs = createDialogs({
      root,
      key,
      closeIcon: "M6 4L12 10L18 4L20 6L14 12L20 18L18 20L12 14L6 20L4 18L10 12L4 6Z",
    });
    this.router = createRouter({
      root,
      key,
      defaultPrefix: "/maestro",
      route: () => this._route,
      parent: (path) => this.above(path),
      dialogs: this.dialogs,
    });
    this._live = new Set();
    this._view = el("main");
    this._header = el("header");
    this.shadowRoot.append(el("style", { text: style }), this._header, this._view);
  }
  set hass(value) {
    this._hass = value;
    for (const form of this._live) form.hass = value;
    if (!this._started && this.isConnected) this.connectedCallback();
    if (this._draw && this._registry !== value.entities) this._draw();
    this._registry = value.entities;
    for (const node of this.shadowRoot.querySelectorAll("[data-id]"))
      node.textContent = value.states[node.dataset.id]?.state || "—";
  }
  connectedCallback() {
    if (!this._hass || this._started) return;
    this._started = true;
    this.dialogs.connect();
    this.router.connect();
    loadHaElements()
      .then(() => this.list())
      .catch((e) => this.error(e));
  }
  _live_(form) {
    this._live.add(form);
    return form;
  }
  _alert(type, text) {
    return el("ha-alert", { alertType: type, text });
  }
  error(e) {
    toast(this, e.message || String(e));
  }
  call(action, data = {}) {
    return this._hass.callWS({ type: "maestro/pools", action, ...data });
  }
  set route(route) {
    const changed = route?.path !== this._route?.path;
    this._route = route;
    if (changed && this._pools) this.show();
  }
  disconnectedCallback() {
    this.dialogs.disconnect();
    this.router.disconnect();
    clearTimeout(this._timer);
    this._started = false;
  }
  async list() {
    try {
      const data = await this.call("list");
      this._pools = data.pools;
      this._shapes = data.shapes;
      this.groups = data.groups;
      this.members = data.members;
      this.show();
    } catch (e) {
      this.error(e);
    }
  }
  go(path, replace = false) {
    this.router.navigate(path, { replace });
  }
  /** The page one level out: an inline pool's parent, or the list. */
  above(path) {
    const [, area, id] = path.split("/");
    if (!id) return area === "blueprints" ? "/pools" : null;
    if (area === "blueprints" || (area === "create" && id === "blueprint")) return "/blueprints";
    const owner = area === "inline" ? id : area === "pools" && this._pools?.find((p) => p.id === id)?.owner;
    return owner ? "/pools/" + owner + "/sub-pools" : "/pools";
  }
  pool(id) {
    return this._pools.find((p) => p.id === id);
  }
  show() {
    const [, area, id, section] = (this._route?.path || "/").split("/");
    this.scrollTop = 0;
    this.section = section || "members";
    const shape = area === "blueprints";
    this.area = area;
    const base = "/" + area + "/" + id;
    const owner = area === "inline" ? id : null;
    const fresh = owner || area === "create";
    const item = shape ? this._shape(id) : this.pool(id);
    if (!fresh && (!id || !item)) {
      this._editing = null;
      this._renderBody();
      return;
    }
    if (this.drafts.has(base)) this._editing = this.drafts.get(base);
    else {
      this.edit(shape || (area === "create" && id === "blueprint") ? "shape" : "pool", fresh ? null : item, owner);
      this._editing.base = base;
      this.drafts.set(base, this._editing);
    }
    this._renderBody();
  }
  edit(kind, item, owner) {
    const draft = structuredClone(
      item ||
        (kind === "pool"
          ? { name: "", id: "", include: [], exclude: [], owner: owner || undefined }
          : { name: "", id: "", slots: [] }),
    );
    delete draft.member_of;
    this._editing = { kind, originalId: item?.id, item: draft, problems: [] };
    if (!this._route) this._renderBody();
  }
  dirty() {
    const saved = { ...this.pool(this._editing.originalId) };
    delete saved.member_of;
    return JSON.stringify(saved) !== JSON.stringify(this._editing.item);
  }
  async commit(action, child) {
    const ed = this._editing,
      { kind, item, originalId } = ed;
    if (child && this.dirty()) {
      toast(this, "Save your changes before converting a sub-pool.");
      return;
    }
    try {
      const { problems } = await this.call(action, {
        kind,
        item: child ? { parent: originalId } : item,
        original: child || originalId,
      });
      if (problems.length) {
        ed.problems = problems;
        this.scrollTop = 0;
        this._renderBody();
        return;
      }
      this.drafts.delete(ed.base);
      if (item.owner && !originalId) this.drafts.delete("/pools/" + item.owner);
      if (child) this.drafts.delete("/pools/" + child);
      if (action === "save" && !originalId)
        this.drafts.delete((kind === "shape" ? "/blueprints/" : "/pools/") + item.id);
      if (action === "delete") this.router.back();
      else if (action === "save" && originalId !== item.id)
        this.go((kind === "shape" ? "/blueprints/" : "/pools/") + item.id, true);
      await this.list();
      toast(this, action === "delete" ? "Deleted" : "Saved");
    } catch (e) {
      this.error(e);
    }
  }
  childIds(p) {
    return [
      ...new Set([
        ...(p.include || []).flatMap((r) => r.target.pool_id || []),
        ...Object.values(p.slots || {})
          .filter((v) => v.startsWith("pool:"))
          .map((v) => v.slice(5)),
      ]),
    ];
  }
  entry(title, subtitle, icon, click, stateId) {
    return el(
      "button",
      { class: "entry", onclick: click },
      el("ha-icon", { icon: "mdi:" + icon }),
      el("span", {}, title, el("small", { text: subtitle })),
      stateId && el("small", { "data-id": stateId, text: this._hass.states[stateId]?.state || "—" }),
      el("ha-icon", { icon: "mdi:chevron-right" }),
    );
  }
  home() {
    const shapes = this.area === "blueprints",
      label = shapes ? "blueprint" : "pool";
    const items = shapes ? this._shapes : this._pools.filter((p) => !p.owner);
    const list = el("ha-card", { class: "list" });
    const draw = (query = "") => {
      const rows = items
        .filter((p) => (p.name + " " + p.id).toLowerCase().includes(query.toLowerCase()))
        .map((p) => {
          const ids = this.members?.[p.id] || [];
          const domains = [...new Set(ids.map((x) => x.split(".")[0]))];
          const info = shapes
            ? p.slots.length + " slots"
            : [ids.length + " members", domains.join(", "), this.childIds(p).length ? "Sub-pools" : ""]
                .filter(Boolean)
                .join(" · ");
          const icon = shapes
            ? "file-document-outline"
            : this.childIds(p).length
              ? "folder-multiple-outline"
              : domains.length === 1
                ? { light: "lightbulb-group-outline", switch: "power-plug-outline" }[domains[0]] || "group"
                : "group";
          return this.entry(p.name, p.broken || info, icon, () =>
            this.go((shapes ? "/blueprints/" : "/pools/") + p.id),
          );
        });
      list.replaceChildren(...(rows.length ? rows : [el("p", { text: "No " + label + "s found." })]));
    };
    draw();
    this._header.replaceChildren(
      shapes ? button("Back", () => this.router.back()) : el("ha-menu-button", { ".hass": this._hass }),
      el("h1", { text: shapes ? "Blueprints" : "Pools" }),
    );
    if (!shapes) this._header.append(button("Blueprints", () => this.go("/blueprints")));
    this._view.replaceChildren(
      el("ha-input", {
        placeholder: "Search " + label + "s",
        "aria-label": "Search " + label + "s",
        clearable: true,
        oninput: (e) => draw(e.target.value),
      }),
      list,
      fab("Add " + label, MDI.plus, () => this.go("/create/" + label)),
    );
  }
  _renderBody() {
    this._live.clear();
    this._draw = null;
    clearTimeout(this._timer);
    const ed = this._editing,
      view = this._view;
    if (!ed) {
      this.home();
      return;
    }
    const p = ed.item,
      pool = ed.kind === "pool";
    if (p.broken) {
      this._header.replaceChildren(button("Back", () => this.router.back()));
      view.replaceChildren(this._alert("error", p.broken));
      return;
    }
    this._header.replaceChildren(
      button("Back", () => this.router.back()),
      el("h1", { text: p.name || (pool ? "New pool" : "New blueprint") }),
      button("Save", () => this.commit("save"), "save"),
    );
    if (pool) this._poolEditor(view);
    else this._shapeEditor(view);
    if (pool) {
      const nav = el("nav");
      for (const name of ["Members", "Sub-pools", "Slots", "Settings", "Entities"]) {
        const path = name.toLowerCase();
        if (!ed.originalId && ["settings", "entities"].includes(path)) continue;
        nav.append(
          button(name, () => this.go(ed.base + "/" + path), path === (this.section || "members") ? "active" : ""),
        );
      }
      const crumbs = [];
      for (let q = this.pool(p.owner); q; q = this.pool(q.owner)) {
        crumbs.unshift(
          button(q.name, () => this.go("/pools/" + q.id + "/sub-pools")),
          " › ",
        );
      }
      view.replaceChildren(
        ...(crumbs.length ? [el("div", { class: "crumbs" }, ...crumbs, p.name || "New pool")] : []),
        nav,
        ...ed.problems.map((x) => this._alert("error", x)),
        ...Array.from(view.children),
      );
    }
    if (ed.originalId && !p.owner && (!pool || this.section === "settings"))
      view.append(
        button(
          pool ? "Delete pool" : "Delete blueprint",
          () =>
            this.dialogs.open(
              "Delete " + p.name + "?",
              el(
                "div",
                { class: "buttons" },
                button("Cancel", () => this.dialogs.close()),
                button("Delete", () => this.dialogs.close(() => this.commit("delete"))),
              ),
            ),
          "danger",
        ),
      );
  }
  subPools(p) {
    const ids = this.childIds(p);
    const options = this._poolOptions(p.id).filter((o) => !ids.includes(o.value) && !this.pool(o.value).owner);
    const box = el("ha-card", {}, el("h2", { text: "Sub-pools" }));
    for (const id of ids) {
      const child = this.pool(id);
      if (!child) continue;
      const inline = child.owner === p.id;
      const row = el(
        "div",
        { class: "child" },
        this.entry(child.name, inline ? "Inline" : "Linked", inline ? "folder-outline" : "link-variant", () =>
          this.go("/pools/" + id),
        ),
      );
      if (this.childIds(this.pool(p.id) || {}).includes(id)) {
        const users = this._pools.filter(
          (x) => this.childIds(x).includes(id) || x.exclude?.some((r) => r.target.pool_id?.includes(id)),
        );
        if (inline || users.length === 1)
          row.append(
            button(inline ? "Move to top level" : "Make inline", () =>
              this.commit(inline ? "promote" : "inline", id),
            ),
          );
      }
      if (!inline && p.include.some((r) => r.target.pool_id?.includes(id)))
        row.append(
          button("Unlink", () => {
            for (const r of p.include)
              if (r.target.pool_id?.includes(id)) {
                r.target.pool_id = r.target.pool_id.filter((x) => x !== id);
                if (!r.target.pool_id.length) delete r.target.pool_id;
              }
            p.include = p.include.filter((r) => Object.keys(r.target).length);
            this._renderBody();
          }),
        );
      box.append(row);
    }
    if (options.length)
      box.append(
        this._form(
          [{ name: "link", label: "Add linked pool", selector: { select: { mode: "dropdown", options } } }],
          {},
          (v) => {
            if (v.link) {
              p.include.push({ target: { pool_id: [v.link] } });
              this._renderBody();
            }
          },
        ),
      );
    box.append(
      this._editing.originalId
        ? button("Add inline pool", () =>
            this.dirty()
              ? toast(this, "Save your changes before adding an inline pool.")
              : this.go("/inline/" + p.id),
          )
        : el("p", { text: "Save this pool before creating inline children." }),
    );
    return box;
  }
  entities(p, settings) {
    const entries = Object.entries((settings ? p.linked : this.groups?.[p.id]) || {});
    return el(
      "ha-card",
      {},
      el("h2", { text: settings ? "Linked settings" : "Pool entities" }),
      entries.length
        ? entries.map(([key, id]) =>
            this.entry(
              key === "summary" ? "Summary" : key.replaceAll("_", " "),
              id,
              settings ? "tune" : "shape-outline",
              () =>
                this.dispatchEvent(
                  new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }),
                ),
              settings ? id : null,
            ),
          )
        : el("p", {
            class: "intro",
            text: settings ? "Choose a blueprint with linked settings in Slots." : "No entities yet.",
          }),
    );
  }
  rows(p, key, others, preview) {
    const domains = [...new Set(Object.keys(this._hass.states).map((id) => id.split(".")[0]))].sort();
    const card = el(
      "ha-card",
      {},
      el(
        "div",
        { class: "row-head" },
        el("h2", { text: key === "include" ? "Include" : "Exclude" }),
        button("+ Row", () => {
          p[key].push({ target: {} });
          this._renderBody();
        }),
      ),
    );
    p[key].forEach((row, i) => {
      const { pool_id = [], ...target } = row.target;
      const form = this._form(
        [
          { name: "target", label: "Entities, devices, areas, floors and labels", selector: { target: {} } },
          { name: "pools", label: "Nested pools", selector: choices(others()) },
          { name: "only", label: "Only these domains", selector: choices(domains) },
        ],
        { target, pools: pool_id, only: row.only || [] },
        (v) => {
          row.target = cleanTarget(v.target, false);
          if (v.pools?.length) row.target.pool_id = v.pools;
          row.only = v.only || [];
          if (v.target?.exclude && key === "include") {
            const excluded = cleanTarget(v.target.exclude, false);
            if (Object.keys(excluded).length) {
              p.exclude.push({ target: excluded });
              this._renderBody();
              return;
            }
          }
          preview();
        },
      );
      card.append(
        el(
          "div",
          { class: "row-box" },
          form,
          button("Remove row", () => {
            p[key].splice(i, 1);
            this._renderBody();
          }),
        ),
      );
    });
    return card;
  }

  _shape(id) {
    return (this._shapes || []).find((x) => x.id === id);
  }
  _form(schema, data, onChange, opts = {}) {
    const f = this._live_(
      el("ha-form", {
        ".hass": this._hass,
        ".data": data,
        ".schema": schema,
        ".computeLabel": (s) => s.label ?? s.name,
        ".computeHelper": (s) => s.helper,
      }),
    );
    f.addEventListener("value-changed", (ev) => {
      ev.stopPropagation();
      f.data = ev.detail.value;
      onChange(ev.detail.value);
    });
    return f;
  }
  _name(id) {
    const w = id?.startsWith("light.")
      ? Object.values(this._hass.states).find((s) => s.attributes?.original === id)
      : null;
    return String((w || this._hass.states[id])?.attributes?.friendly_name || id).trim();
  }
  _poolOptions(exclude) {
    return this._pools
      .filter((p) => !p.broken && (!p.owner || p.owner === this._editing.item.id) && p.id !== exclude)
      .map((p) => ({ value: p.id, label: p.name }));
  }
  _shapeEditor(view) {
    const ed = this._editing,
      sh = ed.item;
    const domains = [...new Set(Object.keys(this._hass.states).map((id) => id.split(".")[0]))]
      .sort()
      .map((d) => ({ value: d, label: d }));
    const classes = [
      ...new Set(
        Object.values(this._hass.states)
          .map((x) => x.attributes?.device_class)
          .filter(Boolean),
      ),
    ]
      .sort()
      .map((d) => ({ value: d, label: d }));
    const shapes = (this._shapes || [])
      .filter((x) => x.id !== ed.originalId)
      .map((x) => ({ value: x.id, label: x.name }));
    const details = this._form(
      [
        { name: "name", label: "Name", required: true, selector: { text: {} } },
        { name: "id", label: "Id", selector: { text: {} } },
      ],
      { name: sh.name, id: sh.id },
      (v) => {
        if (!ed.originalId && v.name !== sh.name && (!sh.id || sh.id === slug(sh.name)))
          v = { ...v, id: slug(v.name) };
        sh.name = v.name;
        sh.id = v.id;
        details.data = v;
      },
    );
    const box = el("div", { class: "rows" });
    // An entity Maestro makes: its kind, the slot whose device it goes on, and its settings.
    const madeFields = (slot) => [
      {
        name: "make",
        label: "What Maestro makes",
        required: true,
        selector: { select: { mode: "dropdown", options: MADE.map(([value, label]) => ({ value, label })) } },
      },
      ...(slot.make === "select"
        ? [
            {
              name: "options",
              label: "Options",
              helper: "Type each one and press Enter.",
              required: true,
              selector: {
                select: {
                  multiple: true,
                  custom_value: true,
                  mode: "dropdown",
                  options: (slot.options || []).map((x) => ({ value: x, label: x })),
                },
              },
            },
            {
              name: "default",
              label: "Start value (optional)",
              selector: {
                select: { mode: "dropdown", options: (slot.options || []).map((x) => ({ value: x, label: x })) },
              },
            },
          ]
        : []),
      ...(slot.make === "number"
        ? [
            {
              type: "grid",
              name: "",
              schema: [
                ["min", "Lowest"],
                ["max", "Highest"],
                ["step", "Step"],
                ["default", "Start value (optional)"],
              ].map(([name, label]) => ({ name, label, selector: { number: { mode: "box", step: "any" } } })),
            },
            { name: "unit", label: "Unit (optional)", selector: { text: {} } },
          ]
        : []),
      ...(slot.make === "switch" ? [{ name: "default", label: "Starts on", selector: { boolean: {} } }] : []),
      ...(slot.make === "sensor"
        ? [
            {
              name: "default",
              label: "Start text (optional)",
              helper: "Automations change it with the action maestro.set_value.",
              selector: { text: {} },
            },
          ]
        : []),
      { name: "icon", label: "Icon (optional)", selector: { icon: {} } },
    ];
    const kindOf = (slot) => (slot.make ? "made" : slot.shape ? "pool" : "entity");
    const dataOf = (slot) => ({ ...slot, kind: kindOf(slot), required: slot.required !== false });
    const schemaOf = (slot, kind = kindOf(slot)) => [
      {
        type: "grid",
        name: "",
        schema: [
          { name: "name", label: "Name (used in automations)", required: true, selector: { text: {} } },
          { name: "label", label: "Label", selector: { text: {} } },
        ],
      },
      {
        name: "kind",
        label: "Holds",
        required: true,
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "entity", label: "One entity" },
              { value: "made", label: "An entity Maestro makes" },
              ...(shapes.length ? [{ value: "pool", label: "A pool made from another blueprint" }] : []),
            ],
          },
        },
      },
      ...(kind === "made"
        ? madeFields(slot)
        : kind === "pool"
          ? [
              {
                name: "shape",
                label: "Blueprint",
                required: true,
                selector: { select: { mode: "dropdown", options: shapes } },
              },
            ]
          : [
              {
                name: "domain",
                label: "Of kind (optional)",
                selector: { select: { multiple: true, custom_value: true, mode: "dropdown", options: domains } },
              },
              {
                name: "device_class",
                label: "Device class (optional)",
                helper: "E.g. power, energy, battery, motion.",
                selector: { select: { multiple: true, custom_value: true, mode: "dropdown", options: classes } },
              },
            ]),
      ...(kind === "made" ? [] : [{ name: "required", label: "Required", selector: { boolean: {} } }]),
    ];
    let forms = [];
    const draw = () => {
      forms = [];
      box.replaceChildren(
        ...sh.slots.map((first, i) => {
          const kind = kindOf(first);
          const f = (forms[i] = this._form(schemaOf(first), dataOf(first), (v) => {
            const slot = sh.slots[i];
            let redraw = v.kind !== kind;
            const next = { name: slug(v.name || "").slice(0, 60) || v.name, label: v.label, required: v.required };
            if (v.kind === "made") {
              Object.assign(next, { make: v.make || "switch", required: false });
              for (const k of ["on", "icon", ...(MADE_FIELDS[next.make] || [])])
                if (v[k] != null && v[k] !== "") next[k] = v[k];
              if (next.make === "number" && slot.make !== "number")
                Object.assign(next, { min: 0, max: 100, step: 1 });
              next.on ??= sh.slots.find((x) => x.name && !x.make && !x.shape)?.name;
              if (next.make !== slot.make) {
                delete next.default;
                redraw = true;
              }
              // The start value is chosen from the options.
              if (next.make === "select" && String(next.options || "") !== String(slot.options || "")) {
                if (!next.options?.includes(next.default)) delete next.default;
                redraw = true;
              }
            } else if (v.kind === "pool") next.shape = v.shape || shapes[0]?.value;
            else {
              if (v.domain?.length) next.domain = v.domain;
              if (v.device_class?.length) next.device_class = v.device_class;
            }
            sh.slots[i] = next;
            if (redraw) {
              draw();
              return;
            }
            f.data = { ...next, kind: v.kind };
            if (kind !== "entity") return;
            // Slots made on this one's device follow its name.
            sh.slots.forEach((x, j) => {
              if (!x.make) return;
              if ((x.on || "") === (slot.name || "")) x.on = next.name;
              forms[j].schema = schemaOf(x);
              forms[j].data = dataOf(x);
            });
          }));
          return el(
            "div",
            { class: "row-box" },
            el(
              "div",
              { class: "row-head" },
              el("span", { class: "row-title", text: first.label || first.name || `Slot ${i + 1}` }),
              el("ha-icon-button", {
                ".path": MDI.delete,
                ".label": "Remove slot",
                title: "Remove slot",
                onclick: () => {
                  sh.slots.splice(i, 1);
                  draw();
                },
              }),
            ),
            f,
          );
        }),
      );
    };
    draw();
    view.replaceChildren(
      ...ed.problems.map((x) => this._alert("error", x)),
      el(
        "ha-card",
        {},
        el(
          "div",
          { class: "card-header" },
          (ed.titleEl = el("h2", { text: ed.originalId ? sh.name || "Blueprint" : "New blueprint" })),
        ),
        el("div", { class: "card-content" }, details),
      ),
      el(
        "ha-card",
        {},
        el("div", { class: "card-header" }, el("h2", { text: "Slots" })),
        el("p", {
          class: "intro",
          text: "What a pool made from this blueprint holds. Read these names from trigger.slots.",
        }),
        el(
          "div",
          { class: "card-content" },
          box,
          el(
            "ha-button",
            {
              class: "add",
              appearance: "filled",
              variant: "neutral",
              size: "small",
              onclick: () => {
                sh.slots.push({ name: "", label: "", required: true });
                draw();
              },
            },
            el("ha-svg-icon", { slot: "start", ".path": MDI.plus }),
            "Add slot",
          ),
        ),
      ),
    );
  }
  _poolEditor(view) {
    const ed = this._editing,
      p = ed.item;
    if (this.section === "sub-pools") {
      view.replaceChildren(this.subPools(p));
      return;
    }
    if (["settings", "entities"].includes(this.section)) {
      view.replaceChildren(this.entities(p, this.section === "settings"));
      return;
    }
    const generated = (name) => (p.owner ? [p.owner, slug(name)].join("_").slice(-60) : slug(name));
    const self = () => new Set([p.id, ed.originalId].filter(Boolean));
    const others = () => this._poolOptions().filter((o) => !self().has(o.value));
    const result = el("div", { class: "members" });
    const drawResult = () => {
      clearTimeout(this._timer);
      const ticket = (this._ticket = (this._ticket || 0) + 1);
      this._timer = setTimeout(async () => {
        try {
          const ids = await this.call("preview", { item: p });
          if (ticket !== this._ticket) return;
          result.replaceChildren(
            el("p", { class: "count", text: `${ids.length} entit${ids.length === 1 ? "y" : "ies"}` }),
            el(
              "div",
              { class: "chips" },
              ids.length
                ? ids.map((id) => el("span", { class: "chip entity", title: id, text: this._name(id) }))
                : el("span", { class: "chip", text: "Nothing in it yet" }),
            ),
          );
        } catch (e) {
          this.error(e);
        }
      }, 150);
    };
    this._draw = drawResult;
    const madeBy = (shape, sl) => {
      const id = this._pools.find((x) => x.id === ed.originalId)?.linked?.[sl.name];
      return id ? "Linked setting · " + id : "Leave empty to create this setting on the pool device.";
    };
    const details = this._form(
      [
        { name: "name", label: "Name", required: true, selector: { text: {} } },
        ...(!ed.originalId
          ? [{ name: "id", label: "Pool ID", helper: "Use this ID in triggers.", selector: { text: {} } }]
          : []),
      ],
      { name: p.name, id: p.id },
      (v) => {
        if (!ed.originalId && v.name !== p.name && (!p.id || p.id === generated(p.name)))
          v = { ...v, id: generated(v.name) };
        p.name = v.name;
        p.id = v.id ?? p.id;
        drawResult();
        details.data = v;
      },
    );
    // Blueprint (fills its slots) and "require same type" (every element is like the first one).
    const shapeOpts = (this._shapes || []).filter((x) => !x.broken).map((x) => ({ value: x.id, label: x.name }));
    const kindForm = this._form(
      [
        ...(shapeOpts.length
          ? [
              {
                name: "shape",
                label: "Made from blueprint",
                selector: { select: { mode: "dropdown", options: [{ value: "", label: "None" }, ...shapeOpts] } },
              },
            ]
          : []),
        {
          name: "same_type",
          label: "Require same type",
          helper:
            "Every entity or pool in it must be like the first one: lights only, or only pools made from one blueprint. Areas and devices then add only that kind of entity.",
          selector: { boolean: {} },
        },
      ],
      { shape: p.shape || "", same_type: !!p.same_type },
      (v) => {
        const redraw = (v.shape || "") !== (p.shape || "");
        if (v.shape) {
          p.shape = v.shape;
          p.slots = p.slots || {};
        } else {
          delete p.shape;
          delete p.slots;
        }
        if (v.same_type) p.same_type = true;
        else delete p.same_type;
        if (redraw) this._renderBody();
        else {
          kindForm.data = v;
          drawResult();
        }
      },
    );
    let slotCard = null;
    const shape = p.shape && this._shape(p.shape);
    if (shape) {
      p.slots = p.slots || {};
      const schema = shape.slots.map((sl) =>
        sl.shape
          ? {
              name: sl.name,
              label: `${sl.label || sl.name} (a ${this._shape(sl.shape)?.name || sl.shape})`,
              required: sl.required !== false,
              selector: {
                select: {
                  mode: "dropdown",
                  options: this._pools
                    .filter((x) => (!x.owner || x.owner === p.id) && x.shape === sl.shape && !self().has(x.id))
                    .map((x) => ({ value: `pool:${x.id}`, label: x.name })),
                },
              },
            }
          : sl.make
            ? {
                name: sl.name,
                label: `${sl.label || sl.name} (made by Maestro)`,
                helper: madeBy(shape, sl),
                selector: { entity: { domain: MADE_DOMAINS[sl.make] } },
              }
            : {
                name: sl.name,
                label: sl.label || sl.name,
                required: sl.required !== false,
                selector: {
                  entity: {
                    ...(sl.domain ? { domain: sl.domain } : {}),
                    ...(sl.device_class ? { device_class: sl.device_class } : {}),
                  },
                },
              },
      );
      const slotForm = this._form(schema, { ...p.slots }, (v) => {
        p.slots = Object.fromEntries(Object.entries(v).filter(([, x]) => x));
        slotForm.data = v;
        drawResult();
      });
      // Fill entity slots from one device: the first matching entity of each slot.
      const fill = this._form(
        [{ name: "device", label: "Fill from a device (optional)", selector: { device: {} } }],
        {},
        (v) => {
          if (!v.device) return;
          const ents = Object.values(this._hass.entities || {})
            .filter((e) => e.device_id === v.device && !e.entity_category && !e.hidden)
            .map((e) => e.entity_id);
          for (const sl of shape.slots) {
            if (sl.shape || sl.make) continue;
            const hit = ents.find(
              (id) =>
                (!sl.domain || sl.domain.includes(id.split(".")[0])) &&
                (!sl.device_class || sl.device_class.includes(this._hass.states[id]?.attributes?.device_class)),
            );
            if (hit) p.slots[sl.name] = hit;
          }
          this._renderBody();
        },
      );
      slotCard = el(
        "ha-card",
        {},
        el("div", { class: "card-header" }, el("h2", { text: `Slots of the blueprint ${shape.name}` })),
        el("p", {
          class: "intro",
          text: "Pick an entity for each slot. They can come from different devices (a plug's switch and another meter's power).",
        }),
        el("div", { class: "card-content" }, fill, slotForm),
      );
    }
    if (this.section === "slots") {
      view.replaceChildren(
        el(
          "ha-card",
          {},
          el("h2", { text: "Blueprint" }),
          kindForm,
          button("Manage blueprints", () => this.go("/blueprints")),
        ),
        ...(slotCard ? [slotCard] : []),
      );
      return;
    }
    drawResult();
    view.replaceChildren(
      el(
        "ha-card",
        {},
        el("h2", { text: "Pool details" }),
        details,
        ed.originalId && el("small", { text: "Pool ID · " + p.id }),
      ),
      this.rows(p, "include", others, drawResult),
      this.rows(p, "exclude", others, drawResult),
      el("ha-card", {}, el("details", {}, el("summary", { text: "Resolved members" }), result)),
    );
  }
}

const MADE = [
  ["select", "A choice (select)"],
  ["number", "A number"],
  ["switch", "An on/off switch"],
  ["sensor", "A text to show (sensor)"],
];
const MADE_FIELDS = {
  select: ["options", "default"],
  number: ["min", "max", "step", "unit", "default"],
  switch: ["default"],
  sensor: ["default"],
};
const MADE_DOMAINS = {
  select: ["select", "input_select"],
  number: ["number", "input_number"],
  switch: ["switch", "input_boolean"],
  sensor: ["sensor", "input_text"],
};
const TARGET_KEYS = ["entity_id", "device_id", "area_id", "floor_id", "label_id"];
const cleanTarget = (x, withExclude = true) => {
  const t = {};
  for (const k of TARGET_KEYS) {
    const v = x?.[k];
    if (v != null && (!Array.isArray(v) || v.length)) t[k] = Array.isArray(v) ? v : [v];
  }
  if (withExclude && x?.exclude) {
    const e = cleanTarget(x.exclude, false);
    if (Object.keys(e).length) t.exclude = e;
  }
  return t;
};
const slug = (s) =>
  (s || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "")
    .slice(0, 60);

const MDI = {
  plus: "M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z",
  delete: "M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z",
};
defineOnce("maestro-panel", MaestroPanel);
