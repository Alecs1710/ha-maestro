"""One immutable-by-convention snapshot shared by entities, previews and triggers."""

from .model import effective_rows, flatten, pool_slot_target
from .pool_resolve import resolve_pool


class Snapshot:
    def __init__(self, definitions, index):
        self.pools = {
            p["id"]: p
            for root in definitions
            for p in (flatten(root) if "inline" in root else [root])
        }
        self.ids = {
            k: resolve_pool(None, p, self.pools, index, frozenset({k})) for k, p in self.pools.items()
        }

    def slots(self, key):
        return self.pools[key].get("slots", {})

    def children(self, key, domain=None):
        p = self.pools[key]
        rows = [*effective_rows(p), {"target": pool_slot_target(p)}]
        return list(
            dict.fromkeys(
                child
                for row in rows
                if not domain or not row.get("only") or domain in row["only"]
                for child in row["target"].get("pool_id", [])
                if child in self.pools and child != key
            )
        )

    def summary(self, key):
        members = self.children(key)
        return dict(
            name=self.pools[key]["name"],
            entities=sorted(self.ids[key]),
            members=members,
            slots=self.slots(key),
            member_slots={k: self.slots(k) for k in members},
        )

    def reaches(self, key, parent, seen):
        if key == parent:
            return True
        if key in seen:
            return False
        seen.add(key)
        return any(self.reaches(k, parent, seen) for k in self.children(key))

    def group(self, key, domain, registered):
        def leaves(k):
            return {e for e in self.ids[k] if e.startswith(domain + ".")}

        remaining = leaves(key)
        nested = []
        for child in self.children(key, domain):
            members = leaves(child)
            entity = registered.get((child, domain))
            if entity and members and members <= remaining and not self.reaches(child, key, set()):
                nested.append(entity)
                remaining -= members
        return nested + sorted(remaining)

    def watches(self, key, slot):
        if key not in self.pools:
            return {}
        result = {}
        children = [] if self.pools[key].get("shape") else self.children(key)
        for member in children or [key]:
            if slot:
                ref = self.slots(member).get(slot)
                if not ref:
                    continue
                ids = self.ids.get(ref[5:], set()) if ref.startswith("pool:") else {ref}
            else:
                ids = self.ids[member]
            for entity in ids & self.ids[key]:
                if member == key or member in self.children(key, entity.split(".")[0]):
                    result.setdefault(entity, []).append((member, self.slots(member)))
        if not slot:
            for entity in self.ids[key]:
                result.setdefault(entity, [(key, self.slots(key))])
        return result
