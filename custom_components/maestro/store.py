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
        return {p.stem for p in self.pools.glob("*.yaml")}

    def list_pools(self, with_parents: bool = True) -> list[dict]:
        out = []
        for path in sorted(self.pools.glob("*.yaml")):
            try:
                out.append(model.normalize_pool(self._read(path)))
            except (OSError, ValueError, yaml.YAMLError) as e:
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
            except (OSError, ValueError, yaml.YAMLError) as e:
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
        return self._normalize(kind, self._read(self._path(self._folder(kind), item_id)))

    def exists(self, kind: str, item_id: str) -> bool:
        folder = self._folder(kind)
        try:
            return self._path(folder, item_id).exists()
        except ValueError:
            return False

    def save(self, kind: str, defn: dict, original_id: str | None = None) -> tuple[list[str], dict]:
        """Validate and save. Returns (problems, saved definition).

        A pool may carry "member_of" (pool ids): it is then added to exactly those pools. Renaming an id
        updates every pool that uses it."""
        member_of = None
        if kind == "pool" and isinstance(defn, dict) and "member_of" in defn:
            defn = dict(defn)
            member_of = [str(x) for x in defn.pop("member_of") or []]
        if kind == "shape":
            d = model.normalize_shape(defn)
            problems = model.validate_shape(d, self.shape_ids() | {d["id"]})
            folder = self.shapes
        else:
            d = model.normalize_pool(defn)
            problems = model.validate_pool(
                d,
                self.pool_ids() | {d["id"]},
                self._shapes_map(),
                self._pool_shapes() | {d["id"]: d.get("shape")},
            )
            folder = self.pools
        if not problems and (original_id != d["id"]) and self.exists(kind, d["id"]):
            problems = [f"Something with the id '{d['id']}' already exists. Choose another name or id."]
        if not problems and kind == "pool":
            problems = self._pool_cycle_problems(d, original_id, member_of)
        if problems:
            return problems, d
        folder.mkdir(parents=True, exist_ok=True)
        target = self._path(folder, d["id"])
        target.write_text(self.dump(d), encoding="utf-8")
        if original_id and original_id != d["id"]:
            self._path(folder, original_id).unlink(missing_ok=True)
            if kind == "pool":
                self._rename_everywhere(original_id, d["id"])
        if member_of is not None:
            self._set_parents(d["id"], member_of)
        return [], d

    def _pool_cycle_problems(
        self, d: dict, original_id: str | None, member_of: list[str] | None
    ) -> list[str]:
        """A pool may not end up inside itself, directly or through other pools."""
        pools = {p["id"]: p for p in self.list_pools(with_parents=False) if not p.get("broken")}
        graph = {
            pid: set(model.pool_references(p))
            for pid, p in pools.items()
            if pid not in (original_id, d["id"])
        }
        graph = {pid: {d["id"] if r == original_id else r for r in refs} for pid, refs in graph.items()}
        graph[d["id"]] = set(model.pool_references(d))
        if member_of is not None:
            for pid, refs in graph.items():
                if pid != d["id"] and pid not in member_of:
                    refs.discard(d["id"])
            for parent in member_of:
                if parent not in graph:
                    return [f"There is no pool '{parent}' to be a member of."]
                if parent == d["id"]:
                    return ["A pool cannot be a member of itself."]
                graph[parent].add(d["id"])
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

    def _set_parents(self, pool_id: str, parents: list[str]) -> None:
        for p in self.list_pools(with_parents=False):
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
            self._path(self.pools, p["id"]).write_text(self.dump(model.normalize_pool(p)), encoding="utf-8")

    def _rename_everywhere(self, old: str, new: str) -> None:
        renamed = {old: new}
        for p in self.list_pools(with_parents=False):
            if not p.get("broken") and old in model.pool_references(p):
                self._path(self.pools, p["id"]).write_text(
                    self.dump(model.rename_pool_references(p, renamed)), encoding="utf-8"
                )

    def delete(self, kind: str, item_id: str) -> list[str]:
        """Delete; refuses a pool that automations or other pools still use."""
        if kind == "pool":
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
