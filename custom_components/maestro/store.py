from __future__ import annotations
import pathlib
import yaml
from . import model


class Store:
    def __init__(self, base: pathlib.Path):
        self.base = base
        self.pools = base / "pools"
        self.shapes = base / "shapes"
        self.linked_ids: dict[tuple[str, str], str] = {}

    def ensure_folders(self) -> None:
        for folder in (self.pools, self.shapes):
            folder.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ YAML files

    @staticmethod
    def dump(d: dict) -> str:
        return yaml.safe_dump(d, sort_keys=False, allow_unicode=True, default_flow_style=False)

    def _path(self, folder: pathlib.Path, item_id: str) -> pathlib.Path:
        if not model.ID.match(item_id or ""):
            raise ValueError("bad id")
        return folder / f"{item_id}.yaml"

    @staticmethod
    def _read(path: pathlib.Path) -> dict:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ValueError("not a mapping")
        data.setdefault("id", path.stem)
        return data

    def pool_ids(self) -> set[str]:
        return {p["id"] for p in self.list_pools(False)}

    def list_pools(self, with_parents: bool = True) -> list[dict]:
        out = []
        paths = sorted(self.pools.glob("*.yaml"))
        roots = {path.stem for path in paths}
        known = set()
        for path in paths:
            try:
                tree = list(model.flatten(self._read(path)))
                keys = [node["id"] for node in tree]
                if len(set(keys)) != len(keys) or any(not model.ID.fullmatch(k) for k in keys):
                    raise ValueError("Invalid or duplicate inline pool ID")
                if any(k in roots or k in known for k in keys[1:]):
                    raise ValueError("Inline ID already in use")
                known.update(keys)
                out.extend(tree)
            except (OSError, TypeError, ValueError, yaml.YAMLError) as e:
                out.append({"id": path.stem, "name": path.stem, "broken": f"Cannot read {path.name}: {e}"})
        if with_parents:
            for p in out:
                p["member_of"] = [
                    q["id"]
                    for q in out
                    if not q.get("broken") and q["id"] != p["id"] and p["id"] in self._included_pools(q)
                ]
        return out

    def add_linked(self, pools: list[dict]) -> list[dict]:
        """Pools with "linked": slot name -> the entity Maestro made for it."""
        shapes = self._shapes_map()
        for p in pools:
            if (
                not p.get("broken")
                and p.get("shape") in shapes
                and (made := model.linked(p, shapes[p["shape"]], self.linked_ids))
            ):
                p["linked"] = made
        return pools

    def filled_pools(self) -> list[dict]:
        """Readable pools with every slot filled, including linked settings."""
        shapes = self._shapes_map()
        return [
            model.fill_linked(p, shapes, self.linked_ids)
            for p in self.list_pools(with_parents=False)
            if not p.get("broken")
        ]

    def linked_entities(self) -> tuple[list[dict], set[str]]:
        """What Maestro has to make for pools: [{pool, pool_name, slot, on}], "on" being the entity whose device
        it goes on. Also the pools whose file or blueprint is not right now, whose entities must stay."""
        shapes = self.list_shapes()
        broken_shapes = {x["id"] for x in shapes if x.get("broken") or x.get("problems")}
        shapes = {x["id"]: x for x in shapes}
        wanted, unsure = [], set()
        for p in self.list_pools(with_parents=False):
            if p.get("broken") or p.get("shape") in broken_shapes:
                unsure.add(p["id"])
            elif p.get("shape") in shapes:
                wanted.extend(
                    {"pool": p["id"], "pool_name": p["name"], "slot": s, "on": p["slots"].get(s.get("on"))}
                    for s in model.linked_slots(p, shapes[p["shape"]])
                )
        return wanted, unsure

    @staticmethod
    def _included_pools(pool: dict) -> list[str]:
        return [x for row in pool.get("include", []) for x in row["target"].get("pool_id", [])]

    def _folder(self, kind: str) -> pathlib.Path:
        return {"pool": self.pools, "shape": self.shapes}[kind]

    @staticmethod
    def _normalize(kind: str, data: dict) -> dict:
        return {"pool": model.normalize_pool, "shape": model.normalize_shape}[kind](data)

    def list_shapes(self) -> list[dict]:
        out = []
        for path in sorted(self.shapes.glob("*.yaml")):
            try:
                d = model.normalize_shape(self._read(path))
                d["problems"] = model.validate_shape(d, self.shape_ids())
                out.append(d)
            except (OSError, TypeError, ValueError, yaml.YAMLError) as e:
                out.append(
                    {
                        "id": path.stem,
                        "name": path.stem,
                        "slots": [],
                        "broken": f"Cannot read {path.name}: {e}",
                    }
                )
        return out

    def shape_ids(self) -> set[str]:
        return {p.stem for p in self.shapes.glob("*.yaml")}

    def _shapes_map(self) -> dict[str, dict]:
        return {s["id"]: s for s in self.list_shapes() if not s.get("broken")}

    def _pool_shapes(self) -> dict[str, str | None]:
        return {p["id"]: p.get("shape") for p in self.list_pools(with_parents=False) if not p.get("broken")}

    def get(self, kind: str, item_id: str) -> dict:
        if kind == "pool":
            for pool in self.list_pools(False):
                if pool["id"] == item_id:
                    return pool
        return self._normalize(kind, self._read(self._path(self._folder(kind), item_id)))

    def exists(self, kind: str, item_id: str) -> bool:
        folder = self._folder(kind)
        try:
            if kind == "pool":
                return item_id in self.pool_ids()
            return self._path(folder, item_id).exists()
        except ValueError:
            return False

    def save(self, kind: str, defn: dict, original_id: str | None = None) -> tuple[list[str], dict]:
        """Validate and save. Returns (problems, saved definition).

        A pool may carry "member_of" (pool ids): it is then added to exactly those pools. Renaming an id
        updates every pool that uses it."""
        if kind == "shape":
            d = model.normalize_shape(defn)
            problems = model.validate_shape(d, self.shape_ids() | {d["id"]})
            if original_id != d["id"] and self.exists(kind, d["id"]):
                problems.append("That blueprint ID already exists.")
            if not problems:
                self.shapes.mkdir(parents=True, exist_ok=True)
                self._path(self.shapes, d["id"]).write_text(self.dump(d), encoding="utf-8")
                if original_id and original_id != d["id"]:
                    self._path(self.shapes, original_id).unlink(missing_ok=True)
            return problems, d

        pools = {p["id"]: p for p in self.list_pools(False)}
        tree = list(model.flatten(defn))
        d = tree[0]
        key = d["id"]
        old = pools.get(original_id)
        if original_id and not old:
            return ["Pool no longer exists."], d
        owner = (old or defn).get("owner")
        if owner:
            if owner not in pools or pools[owner].get("broken"):
                return ["Parent no longer exists."], d
            d["owner"] = owner
        if (
            old
            and original_id != key
            and (owner or any(p.get("owner") == original_id for p in pools.values()))
        ):
            return ["Keep the ID of an inline pool or its parent."], d
        if old:
            del pools[original_id]
        for node in tree:
            if node["id"] in pools:
                return ["That pool ID already exists."], d
            pools[node["id"]] = node
        if owner and not old:
            pools[owner]["include"].append({"target": {"pool_id": [key]}})
        changed = {key}
        if owner:
            changed.add(owner)
        if old and original_id != key:
            for pid, pool in pools.items():
                if not pool.get("broken") and original_id in model.pool_references(pool):
                    pools[pid] = model.rename_pool_references(pool, {original_id: key})
                    changed.add(pid)
        if "member_of" in defn and not owner:
            parents = defn["member_of"] or []
            if key in parents:
                return ["A pool cannot be a member of itself."], d
            if set(parents) - pools.keys():
                return ["Unknown parent pool."], d
            changed.update(self._set_parents(pools, key, parents))
        shapes = self._shapes_map()
        types = {k: v.get("shape") for k, v in pools.items()}
        for pid in {node["id"] for node in tree} | ({owner} if owner and not old else set()):
            problems = model.validate_pool(pools[pid], set(pools), shapes, types)
            if problems:
                return problems, d
        for pid, pool in pools.items():
            if pool.get("broken"):
                continue
            for ref in model.pool_references(pool):
                if pools.get(ref, {}).get("owner") not in (None, pid):
                    return ["Move the inline pool to top level before sharing it."], d
            if pool.get("owner") == key and pid not in self._members(d):
                return ["Move the inline pool to top level before removing it."], d
        for node in tree:
            problems = self._pool_cycle_problems(node, pools)
            if problems:
                return problems, d
        self.pools.mkdir(parents=True, exist_ok=True)
        for pid in changed:
            self._write_tree(pools, pid)
        if old and original_id != key:
            self._path(self.pools, original_id).unlink(missing_ok=True)
        return [], d

    def _members(self, pool):
        return self._included_pools(pool) + model.pool_slot_target(pool).get("pool_id", [])

    def _write_tree(self, pools, key):
        while pools[key].get("owner"):
            key = pools[key]["owner"]

        def pack(pid):
            data = dict(pools[pid])
            data.pop("owner", None)
            children = [pack(k) for k, p in pools.items() if p.get("owner") == pid]
            if children:
                data["inline"] = children
            return data

        path = self._path(self.pools, key)
        temp = path.with_suffix(".tmp")
        temp.write_text(self.dump(pack(key)), encoding="utf-8")
        temp.replace(path)

    def convert(self, key, parent, inline):
        pools = {p["id"]: p for p in self.list_pools(False)}
        child = pools.get(key)
        if not child or child.get("broken") or key not in self._members(pools.get(parent, {})):
            return ["Choose a direct sub-pool."]
        if inline:
            users = [k for k, p in pools.items() if not p.get("broken") and key in model.pool_references(p)]
            if child.get("owner") or users != [parent] or self._pool_cycle_problems(child, pools):
                return ["Only a linked pool used by one parent can become inline."]
            child["owner"] = parent
            self._write_tree(pools, parent)
            self._path(self.pools, key).unlink()
        else:
            if child.get("owner") != parent:
                return ["Choose an inline child of this pool."]
            del child["owner"]
            self._write_tree(pools, key)
            self._write_tree(pools, parent)
        return []

    def _pool_cycle_problems(self, d, pools):
        graph = {k: set(model.pool_references(p)) for k, p in pools.items() if not p.get("broken")}
        path: list[str] = []

        def walk(node: str, seen: set[str]) -> bool:
            for nxt in sorted(graph.get(node, ())):
                if nxt == d["id"]:
                    path.append(nxt)
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    path.append(nxt)
                    if walk(nxt, seen):
                        return True
                    path.pop()
            return False

        if walk(d["id"], set()):
            names = [pools.get(x, {}).get("name", x) if x != d["id"] else d["name"] for x in [d["id"], *path]]
            return ["This would put the pool inside itself: " + " → ".join(names) + "."]
        return []

    def _set_parents(self, pools, pool_id, parents):
        for p in pools.values():
            if p.get("broken") or p["id"] == pool_id:
                continue
            has = pool_id in self._included_pools(p)
            want = p["id"] in parents
            if has == want:
                continue
            rows = [dict(r, target=dict(r["target"])) for r in p["include"]]
            if want:
                row = next((r for r in rows if not r.get("only")), None)
                if row is None:
                    rows.append({"target": {"pool_id": [pool_id]}})
                else:
                    row["target"]["pool_id"] = [*row["target"].get("pool_id", []), pool_id]
            else:
                for r in rows:
                    if pool_id in r["target"].get("pool_id", []):
                        r["target"]["pool_id"] = [x for x in r["target"]["pool_id"] if x != pool_id]
                        if not r["target"]["pool_id"]:
                            del r["target"]["pool_id"]
                rows = [r for r in rows if r["target"]]
            p["include"] = rows
            yield p["id"]

    def delete(self, kind: str, item_id: str) -> list[str]:
        """Delete; refuses a pool that automations or other pools still use."""
        if kind == "pool":
            if any(p.get("owner") == item_id for p in self.list_pools(False)):
                return ["Move inline children to top level before deleting this pool."]
            users = self.pool_users(item_id)
            if users:
                return [f"'{item_id}' is used by: {', '.join(users)}. Remove it there first."]
        if kind == "shape":
            users = [
                f"pool {p['name']}" for p in self.list_pools(with_parents=False) if item_id == p.get("shape")
            ]
            users += [
                f"shape {x['name']}"
                for x in self.list_shapes()
                if x["id"] != item_id and any(sl.get("shape") == item_id for sl in x["slots"])
            ]
            if users:
                return [f"'{item_id}' is used by: {', '.join(users)}. Remove it there first."]
        folder = self._folder(kind)
        self._path(folder, item_id).unlink(missing_ok=True)
        return []

    def pool_users(self, pool_id: str) -> list[str]:
        users = []
        for p in self.list_pools():
            if not p.get("broken") and pool_id in model.pool_references(p) and p["id"] != pool_id:
                users.append(f"pool {p['name']}")
        return users
