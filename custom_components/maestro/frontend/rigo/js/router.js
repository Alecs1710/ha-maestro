// Rigo: every page of a panel has its own address, and Back goes one level out.

/** A router for a panel's pages. The panel keeps deciding what each path shows (in its `set route`); this moves
 * between paths the way the browser expects.
 *   route:         () => Home Assistant's route object for the panel ({prefix, path}), as last given to it
 *   root:          the panel's shadow root (for captureTabs)
 *   defaultPrefix: the panel's URL path ("/example") until Home Assistant has given a route
 *   parent:        (path, state) => the path one level out ("/items/1" => "/items"), or null for a top page. `state`
 *                  is the page's history state, for pages that share a path
 *   tabs:          the tab paths without slashes (["overview", "items"]), for captureTabs
 *   dialogs:       createDialogs(...) result, if the panel has dialogs: moving to a page reuses a dialog's entry
 *   key:           prefix of the history-state key (`${key}Page`), one per panel
 * Call connect() in connectedCallback and disconnect() in disconnectedCallback.
 *
 * The history holds only the pages above the one shown: a page of the same level (another tab, another item) takes the
 * place of the one before. So the browser's Back, the phone's and the panel's arrow all go from an item to its list,
 * and from a top page to wherever the user was before the panel. */
export function createRouter({ route, root, defaultPrefix, parent = () => null, tabs = [], dialogs = null, key = "rigo" }) {
  const P = key + "Page";
  const prefix = () => route()?.prefix || defaultPrefix;
  /** The paths from a top page down to this one. */
  const lineage = (path, state) => {
    const out = [path];
    for (let up = parent(path, state || {}); up != null && out.length < 20; up = parent(up, {})) out.unshift(up);
    return out;
  };
  /** The page shown: `n` counts the entries this panel added before it, `under`: the entry before it is the panel's. */
  const here = () => {
    const full = location.pathname, state = history.state || {};
    if (full !== prefix() && !full.startsWith(prefix() + "/")) return null;
    const path = full.slice(prefix().length) || "/";
    const mine = state[P]?.path === path ? state[P] : {};
    return { path, state, n: mine.n || 0, under: !!mine.under };
  };
  const write = (push, path, n, under, state) => {
    const next = { ...history.state, ...state, [P]: { path, n, under } };
    for (const k of dialogs?.stateKeys || []) delete next[k];
    history[push ? "pushState" : "replaceState"](next, "", prefix() + path);
  };
  const tell = (replace) => window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
  let last = null;
  /** Go to a path under the panel ("/items/1"). `state` is merged into the history state. `replace` takes the place of
   * the page shown whatever its level (a new item that got its id). */
  function navigate(path, { replace = false, state = {} } = {}) {
    const from = here() || { path: "/", state: {}, n: 0, under: false };
    const above = Object.fromEntries(Object.keys(state).map((k) => [k, null]));
    const line = lineage(path, state), depth = lineage(from.path, from.state).length;
    // An open dialog has an entry of its own over the page: it becomes the new page.
    const dialog = !!dialogs?.owns();
    if (dialog) dialogs.dismiss();
    let pushed = false;
    if (replace || line.length <= depth) write(false, path, from.n + (dialog ? 1 : 0), from.under || dialog, state);
    else {
      // Deeper: the pages in between get their entries too, so Back passes through each level.
      const [level, ...deeper] = line.slice(depth - 1);
      if (!dialog && level !== from.path) write(false, level, from.n, from.under, above);
      deeper.forEach((p, i) => {
        const push = !(dialog && i === 0);
        pushed ||= push;
        write(push, p, from.n + i + 1, true, p === path ? state : above);
      });
    }
    last = here();
    tell(!pushed);
  }
  /** One level out: Back, or the parent in this page's place if it was opened by its address. */
  function back() {
    const at = here();
    if (at?.under) history.back();
    else if (at) navigate(lineage(at.path, at.state).at(-2) ?? "/", { replace: true });
  }
  /** After Back: land one level out of the page that was left, also when that page had been opened from elsewhere. */
  function onPop() {
    const at = here(), left = last;
    if (!at || !left || at.n >= left.n) { last = at; return; } // out of the panel, Forward, or a dialog that closed
    const line = lineage(left.path, left.state), depth = lineage(at.path, at.state).length;
    if (depth >= line.length && (at.under || line.length === 1)) { history.back(); return; } // not further out yet
    const want = line[Math.min(depth, line.length - 1) - 1];
    if (want !== at.path) {
      write(false, want, at.n, at.under, {});
      last = here();
      tell(true);
    } else last = at;
  }
  /** Home Assistant's tab bar (hass-tabs-subpage) changes the address itself: take its clicks, so tabs follow the same
   * rules as other pages. Ctrl-, Shift-, Alt-, Meta- and middle-clicks still open a browser tab as usual. */
  function captureTabs() {
    root.addEventListener("click", (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const link = e.composedPath().find((n) => n?.tagName === "A" && n.getAttribute("href"));
      const href = link?.getAttribute("href") || "";
      const tab = href.startsWith(prefix() + "/") ? href.slice(prefix().length + 1) : null;
      if (!tab || !(typeof tabs === "function" ? tabs() : tabs).includes(tab)) return;
      e.preventDefault();
      e.stopPropagation();
      if (route()?.path !== "/" + tab) navigate("/" + tab);
    }, true);
  }
  return {
    navigate, back, captureTabs,
    connect() { last = here(); window.addEventListener("popstate", onPop); },
    disconnect() { window.removeEventListener("popstate", onPop); last = null; },
  };
}
