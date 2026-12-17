import { test } from "node:test";
import assert from "node:assert/strict";
class Element {
  children = [];
  listeners = {};
  attachShadow() {
    this.shadowRoot = new Element();
  }
  append(...kids) {
    this.children.push(...kids);
  }
  replaceChildren(...kids) {
    this.children = kids;
  }
  addEventListener(name, fn) {
    this.listeners[name] = fn;
  }
  setAttribute(name, value) {
    this[name] = value;
  }
  querySelectorAll() {
    return [];
  }
}
globalThis.HTMLElement = Element;
globalThis.document = { createElement: () => new Element() };
globalThis.customElements = { get: () => null, define() {} };
const { MaestroPanel } = await import("../../custom_components/maestro/frontend/maestro-panel.js");
function panel() {
  const p = new MaestroPanel();
  p._pools = [];
  p._shapes = [];
  p.hass = { states: { "light.a": { attributes: {} } }, callWS: async () => [] };
  return p;
}
test("editable include and exclude rows keep only and nested pools", () => {
  const p = panel();
  p.edit("pool", { id: "all", name: "All", include: [{ target: {} }], exclude: [] });
  const form = [...p._live].find((f) => f.schema.some((s) => s.name === "only"));
  form.listeners["value-changed"]({
    stopPropagation() {},
    detail: { value: { target: { area_id: "work" }, pools: ["a"], only: ["light"] } },
  });
  assert.deepEqual(p._editing.item.include, [{ target: { area_id: ["work"], pool_id: ["a"] }, only: ["light"] }]);
});
test("blueprint and pool slot editors", () => {
  const p = panel(),
    shape = { id: "outlet", name: "Outlet", slots: [{ name: "mode", make: "switch" }] };
  p._shapes = [shape];
  p.edit("shape", shape);
  assert.ok([...p._live].some((f) => f.data.kind === "made"));
  p.edit("pool", { id: "a", name: "A", shape: "outlet", include: [], exclude: [] });
  assert.ok([...p._live].some((f) => f.schema.some((s) => s.name === "mode")));
});
test("preview uses the current draft", async () => {
  const p = panel(),
    calls = [];
  p.call = async (action, { item }) => {
    calls.push([action, item.name]);
    return ["light.a"];
  };
  p.edit("pool");
  p._editing.item.name = "Room";
  p._draw();
  await new Promise((resolve) => setTimeout(resolve, 200));
  assert.deepEqual(calls, [["preview", "Room"]]);
});

test("route keeps an inline draft across section changes and Back", () => {
  const p = panel();
  p._pools = [{ id: "room", name: "Room", include: [], exclude: [] }];
  p.route = { path: "/inline/room" };
  const form = [...p._live].find((f) => f.schema.some((s) => s.name === "name"));
  form.listeners["value-changed"]({ stopPropagation() {}, detail: { value: { name: "Desk" } } });
  assert.equal(p._editing.item.id, "room_desk");
  assert.equal(p._editing.item.owner, "room");
  p.route = { path: "/inline/room/slots" };
  assert.equal(p.section, "slots");
  p.route = { path: "/inline/room" };
  assert.equal(p._editing.item.name, "Desk");
  assert.equal(p.section, "members");
});
test("each page knows the one a level out", () => {
  const p = panel();
  p._pools = [{ id: "room" }, { id: "room_desk", owner: "room" }];
  const above = {
    "/": null,
    "/pools": null,
    "/pools/room/slots": "/pools",
    "/pools/room_desk": "/pools/room/sub-pools",
    "/inline/room/members": "/pools/room/sub-pools",
    "/create/pool": "/pools",
    "/create/blueprint": "/blueprints",
    "/blueprints/outlet": "/blueprints",
    "/blueprints": "/pools",
  };
  for (const [path, want] of Object.entries(above)) assert.equal(p.above(path), want, path);
});
test("inline children stay off the main list and have their own route", () => {
  const p = panel();
  p._pools = [
    { id: "room", name: "Room", include: [{ target: { pool_id: ["room_desk"] } }], exclude: [] },
    { id: "room_desk", owner: "room", name: "Desk", include: [], exclude: [] },
  ];
  p.route = { path: "/pools" };
  assert.equal(p._view.children[1].children.length, 1);
  p.route = { path: "/pools/room/sub-pools" };
  assert.deepEqual(p.childIds(p._editing.item), ["room_desk"]);
  p.route = { path: "/pools/room_desk/entities" };
  assert.equal(p._editing.originalId, "room_desk");
  assert.equal(p.section, "entities");
});
