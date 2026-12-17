import math
import re

ENTITY = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
ID = re.compile(r"^[a-z0-9_]{1,60}$")
DOMAIN = re.compile(r"^[a-z0-9_]+$")
TARGET_KEYS = ("entity_id", "device_id", "area_id", "floor_id", "label_id", "pool_id")


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return s[:60] or "pool"


# ---------------------------------------------------------------- normalizing


def as_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v is not None and str(v) != ""]
    return [str(value)]


def normalize_target(target):
    t = target if isinstance(target, dict) else {}
    return {k: list(dict.fromkeys(as_list(t.get(k)))) for k in TARGET_KEYS}


def target_is_empty(target):
    has_slots = isinstance(target, dict) and bool(as_list(target.get("slot_id")))
    return not has_slots and not any(normalize_target(target).values())


def _pool_rows(value):
    rows = []
    for r in value if isinstance(value, list) else [value] if isinstance(value, dict) else []:
        if not isinstance(r, dict):
            continue
        row = {"target": {k: v for k, v in normalize_target(r.get("target")).items() if v}}
        only = list(dict.fromkeys(as_list(r.get("only"))))
        if only:
            row["only"] = only
        rows.append(row)
    return rows


def normalize_pool(defn):
    d = dict(defn or {})
    d["name"] = str(d.get("name") or "").strip()
    d["id"] = str(d.get("id") or slug(d["name"]))
    if "include" not in d and ("target" in d or "domains" in d):  # older pools: one target, optional domains
        d["include"] = [{"target": d.get("target"), "only": d.get("domains")}]
    d.pop("target", None)
    d.pop("domains", None)
    d.pop("member_of", None)  # stored in the parent pools, not here
    d.pop("linked", None)  # the entities Maestro makes for it; worked out from the blueprint, never stored
    d["include"] = _pool_rows(d.get("include"))
    d["exclude"] = _pool_rows(d.get("exclude"))
    if d.pop("members_shape", None):  # 2.4 collections: "holds pools of one shape" is now "require same type"
        d["same_type"] = True
    if d.get("same_type"):
        d["same_type"] = True
    else:
        d.pop("same_type", None)
    if d.get("shape"):
        d["shape"] = str(d["shape"])
    else:
        d.pop("shape", None)
    if d.get("shape"):
        d["slots"] = {str(k): _slot_value(v) for k, v in (d.get("slots") or {}).items() if _slot_value(v)}
    else:
        d.pop("slots", None)
    return d


# ---------------------------------------------------------------- shapes

# What Maestro can make for a slot ("make"), each with the helper kinds that can stand in for it.
MAKES = {
    "select": ("select", "input_select"),
    "number": ("number", "input_number"),
    "switch": ("switch", "input_boolean"),
    "sensor": ("sensor", "input_text"),
}


def _normalize_made(x, slot, slots):
    """A slot Maestro fills itself with a linked entity, on the device of the entity in the slot "on":
    {name: mode, make: select, options: [Auto, Manual], default: Auto, on: switch}
    {name: limit, make: number, min: 50, max: 100, step: 5, unit: "%", default: 80, on: battery}
    {name: away, make: switch, on: battery}        {name: device, make: sensor, on: switch}"""
    kind = slot["make"] = str(x["make"])
    slot["required"] = False  # Maestro fills it; a pool may still name an entity of its own
    anchors = [
        str(s.get("name") or "").strip()
        for s in slots
        if isinstance(s, dict) and not s.get("make") and not s.get("shape")
    ]
    on = str(x.get("on") or "") or (anchors[0] if anchors else "")
    if on:
        slot["on"] = on
    if x.get("icon"):
        slot["icon"] = str(x["icon"])
    if kind == "select":
        slot["options"] = list(dict.fromkeys(as_list(x.get("options"))))
    if kind == "number":
        for key, usual in (("min", 0), ("max", 100), ("step", 1)):
            slot[key] = _plain_number(x.get(key), usual)
        if x.get("unit"):
            slot["unit"] = str(x["unit"])
    default = x.get("default")
    if default not in (None, ""):
        slot["default"] = (
            _plain_number(default, default)
            if kind == "number"
            else _truthy(default)
            if kind == "switch"
            else str(default)
        )


def _truthy(value):
    return value.strip().lower() in ("on", "true", "yes", "1") if isinstance(value, str) else bool(value)


def _plain_number(value, otherwise):
    """A number as YAML would write it (5, not 5.0); anything else is kept for validate_shape to report."""
    if value in (None, ""):
        return otherwise
    try:
        v = float(value)
    except (TypeError, ValueError):
        return value
    return int(v) if math.isfinite(v) and v == int(v) else v


def normalize_shape(defn):
    """A shape: named slots a pool can fill. A slot holds one entity (optionally of some domains and device
    classes), one pool of another shape, or an entity Maestro makes for it (see _normalize_made)."""
    d = dict(defn or {})
    d["name"] = str(d.get("name") or "").strip()
    d["id"] = str(d.get("id") or slug(d["name"]))
    slots = []
    for x in d.get("slots") or []:
        if not isinstance(x, dict):
            continue
        slot = {
            "name": str(x.get("name") or "").strip(),
            "label": str(x.get("label") or x.get("name") or "").strip(),
            "required": bool(x.get("required", True)),
        }
        if x.get("make"):
            _normalize_made(x, slot, d.get("slots") or [])
        elif x.get("shape"):
            slot["shape"] = str(x["shape"])
        else:
            if as_list(x.get("domain")):
                slot["domain"] = as_list(x.get("domain"))
            if as_list(x.get("device_class")):
                slot["device_class"] = as_list(x.get("device_class"))
        slots.append(slot)
    d["slots"] = slots
    return d


def validate_shape(defn, shapes=None):
    d = normalize_shape(defn)
    errors = []
    if not d["name"]:
        errors.append("Give the shape a name.")
    if not ID.match(d["id"]):
        errors.append("The id may only contain lowercase letters, digits and _.")
    if not d["slots"]:
        errors.append("Add at least one slot.")
    seen = set()
    for i, slot in enumerate(d["slots"], 1):
        where = f"Slot {i}"
        if not ID.match(slot["name"]):
            errors.append(f"{where}: give it a name of lowercase letters, digits and _ (like power).")
        elif slot["name"] in seen:
            errors.append(f"{where}: there is already a slot '{slot['name']}'.")
        seen.add(slot["name"])
        if slot.get("shape"):
            if slot["shape"] == d["id"]:
                errors.append(f"{where}: a shape cannot contain itself.")
            elif shapes is not None and slot["shape"] not in shapes:
                errors.append(f"{where}: there is no shape '{slot['shape']}'.")
        for dom in slot.get("domain", []):
            if not DOMAIN.match(dom):
                errors.append(f"{where}: '{dom}' is not a domain (like sensor).")
        if slot.get("make"):
            errors.extend(f"{where}: {e}" for e in _made_problems(slot, d["slots"]))
    return errors


def _made_problems(slot, slots):
    kind, default = slot["make"], slot.get("default")
    if kind not in MAKES:
        return [f"Maestro cannot make a '{kind}' (only {', '.join(MAKES)})."]
    errors = []
    if slot.get("on") and not any(
        s["name"] == slot["on"] and not s.get("make") and not s.get("shape") for s in slots
    ):
        errors.append(f"'{slot['on']}' is not a slot with an entity, so its device is not known.")
    if kind == "select":
        if not slot["options"]:
            errors.append("add the options to choose from.")
        elif default is not None and default not in slot["options"]:
            errors.append(f"'{default}' (the start value) is not one of the options.")
    if kind == "number":
        numbers = [slot["min"], slot["max"], slot["step"], *([] if default is None else [default])]
        if not all(isinstance(n, (int, float)) and math.isfinite(n) for n in numbers):
            errors.append("the lowest, highest, step and start values must be numbers.")
        elif slot["min"] >= slot["max"] or slot["step"] <= 0:
            errors.append("the lowest value must be below the highest, and the step above 0.")
        elif default is not None and not slot["min"] <= default <= slot["max"]:
            errors.append("the start value must be between the lowest and the highest.")
    return errors


def linked_slots(pool, shape):
    """The slots of a (normalized) pool that Maestro fills with an entity of its own."""
    filled = pool.get("slots") or {}
    return [
        s for s in normalize_shape(shape)["slots"] if s.get("make") in MAKES and not filled.get(s["name"])
    ]


def linked_entity_id(pool_id, slot):
    """The id a linked entity gets, unless it is taken or you rename it in Home Assistant."""
    return f"{slot['make']}.{pool_id}_{slot['name']}"


def linked(pool, shape, entity_ids=None):
    """Slot name -> entity id of the entities Maestro makes for a pool.
    entity_ids: (pool id, slot name) -> the id it really has."""
    return {
        s["name"]: (entity_ids or {}).get((pool["id"], s["name"])) or linked_entity_id(pool["id"], s)
        for s in linked_slots(pool, shape)
    }


def fill_linked(pool, shapes, entity_ids=None):
    """The pool with the slots Maestro fills itself filled in, as it runs."""
    made = linked(pool, shapes[pool["shape"]], entity_ids) if pool.get("shape") in shapes else {}
    return {**pool, "slots": {**(pool.get("slots") or {}), **made}} if made else pool


def slot_names(shape):
    return [s["name"] for s in normalize_shape(shape)["slots"]]


def _slot_value(v):
    """A slot's value: an entity id, or 'pool:<id>' for a pool slot."""
    return str(v).strip() if v not in (None, "") else None


def pool_slot_target(pool):
    """The target made of a shaped pool's filled slots."""
    entities = [v for v in (pool.get("slots") or {}).values() if v and not str(v).startswith("pool:")]
    pools = [str(v)[5:] for v in (pool.get("slots") or {}).values() if v and str(v).startswith("pool:")]
    t = {}
    if entities:
        t["entity_id"] = entities
    if pools:
        t["pool_id"] = pools
    return t


def pool_references(pool):
    """Ids of the pools a (normalized) pool includes or excludes."""
    refs = list(pool_slot_target(pool).get("pool_id", []))
    for row in pool.get("include", []) + pool.get("exclude", []):
        refs.extend(p for p in row["target"].get("pool_id", []) if p not in refs)
    return refs


def rename_pool_references(pool, renamed):
    """A copy of a (normalized) pool with pool ids renamed."""
    d = dict(pool)
    if "slots" in d:
        d["slots"] = {
            name: "pool:" + renamed.get(value[5:], value[5:]) if value.startswith("pool:") else value
            for name, value in d["slots"].items()
        }
    for key in ("include", "exclude"):
        d[key] = [
            {
                **row,
                "target": {**row["target"], "pool_id": [renamed.get(p, p) for p in row["target"]["pool_id"]]},
            }
            if row["target"].get("pool_id")
            else row
            for row in d[key]
        ]
    return d


# ---------------------------------------------------------------- validation


def _validate_target(where, target, errors, pools, slots=None):
    t = normalize_target(target)
    used_slots = as_list((target or {}).get("slot_id")) if isinstance(target, dict) else []
    for name in used_slots:
        if slots is None:
            errors.append(f"{where}: slots (like '{name}') only work in an automation that runs For each.")
        elif name not in slots:
            errors.append(f"{where}: there is no slot '{name}' in the shape it runs for.")
    if not any(t.values()) and not used_slots:
        errors.append(f"{where}: choose what it applies to (entities, areas, devices, labels or pools).")
        return
    for e in t["entity_id"]:
        if not ENTITY.match(e):
            errors.append(f"{where}: '{e}' is not an entity id (like light.porch).")
    if pools is not None:
        for p in t["pool_id"]:
            if p not in pools:
                errors.append(f"{where}: unknown pool {p}")


def validate_pool(defn, pools=None, shapes=None, pool_shapes=None):
    """shapes: shape id -> shape; pool_shapes: pool id -> its shape id (None for none). Both optional."""
    d = normalize_pool(defn)
    errors = []
    if not d["name"]:
        errors.append("Give the pool a name.")
    if not ID.match(d["id"]):
        errors.append("The id may only contain lowercase letters, digits and _.")
    if d.get("shape") and shapes is not None:
        shape = shapes.get(d["shape"])
        if shape is None:
            errors.append(f"There is no shape '{d['shape']}'.")
        else:
            by_name = {x["name"]: x for x in normalize_shape(shape)["slots"]}
            for name in d["slots"]:
                if name not in by_name:
                    errors.append(f"Slot '{name}' is not in the shape {shape['name']}.")
            for name, slot in by_name.items():
                v = d["slots"].get(name)
                label = slot["label"] or name
                if not v:
                    if slot["required"]:
                        errors.append(f"Fill the slot '{label}'.")
                elif slot.get("shape"):
                    if not v.startswith("pool:"):
                        errors.append(f"Slot '{label}': choose a pool of shape {slot['shape']}.")
                    elif pool_shapes is not None and pool_shapes.get(v[5:], "") != slot["shape"]:
                        errors.append(f"Slot '{label}': the pool '{v[5:]}' is not of shape {slot['shape']}.")
                else:
                    if not ENTITY.match(v):
                        errors.append(f"Slot '{label}': '{v}' is not an entity id.")
                    elif (domains := slot.get("domain") or MAKES.get(slot.get("make"))) and v.split(".")[
                        0
                    ] not in domains:
                        errors.append(f"Slot '{label}': {v} is not a {' or '.join(domains)}.")
    if d.get("same_type"):
        errors.extend(same_type_problems(d, pool_shapes, shapes))
    for key, label in (("include", "Contains"), ("exclude", "Leave out")):
        for i, row in enumerate(d[key], 1):
            where = f"{label} {i}"
            _validate_target(where, row["target"], errors, pools)
            if d["id"] in row["target"].get("pool_id", []):
                errors.append(f"{where}: a pool cannot contain itself.")
            for dom in row.get("only", []):
                if not DOMAIN.match(dom):
                    errors.append(f"{where}: '{dom}' is not a domain (like light).")
    return errors


def element_type(kind, value, pool_shapes=None):
    """The type of one element of a pool: an entity's domain, or a pool's blueprint (None: not known yet)."""
    if kind == "entity_id":
        return ("domain", value.split(".")[0])
    if kind == "pool_id":
        shape = (pool_shapes or {}).get(value)
        return ("shape", shape) if shape else ("pool", None)
    return None


def first_type(d, pool_shapes=None):
    """With "require same type", the first entity or pool a pool contains sets the type of all the others."""
    for row in d.get("include") or []:
        for kind in ("entity_id", "pool_id"):
            for v in row["target"].get(kind) or []:
                return element_type(kind, v, pool_shapes)
    return None


def same_type_problems(d, pool_shapes=None, shapes=None):
    want = first_type(d, pool_shapes)
    if want is None:
        return []

    def label(t):
        if t[0] == "domain":
            return f"a {t[1]}"
        if t[0] == "shape":
            name = ((shapes or {}).get(t[1]) or {}).get("name") or t[1]
            return f"a pool made from the blueprint {name}"
        return "a pool without a blueprint"

    out = []
    for row in d["include"]:
        for kind in ("entity_id", "pool_id"):
            for v in row["target"].get(kind) or []:
                t = element_type(kind, v, pool_shapes)
                if pool_shapes is None and kind == "pool_id" and want[0] != "domain":
                    continue  # can't tell without the other pools
                if t != want:
                    out.append(f"Same type is required: {v} is not {label(want)} like the first element.")
        if want[0] != "domain" and any(
            row["target"].get(k) for k in ("area_id", "device_id", "floor_id", "label_id")
        ):
            out.append(
                "Same type is required: this pool holds pools, so areas, devices, floors and labels can't be added."
            )
    return out


def effective_rows(d):
    """Rows as they resolve: with "require same type" and an entity first, areas and devices only add that domain."""
    rows = d.get("include") or []
    t = first_type(d) if d.get("same_type") else None
    if t and t[0] == "domain":
        rows = [r if r.get("only") else {**r, "only": [t[1]]} for r in rows]
    return rows


def flatten(pool, owner=None):
    """Expand a YAML tree. Explicit rows retain filters when changing ownership."""
    node = normalize_pool(pool)
    children = node.pop("inline", [])
    node.pop("owner", None)
    if owner:
        node["owner"] = owner
    yield node
    for child in children:
        if not isinstance(child, dict):
            raise ValueError("An inline pool must be a mapping")
        if not child.get("id"):
            child = dict(child, id=(node["id"] + "_" + slug(child.get("name")))[-60:])
        subtree = flatten(child, node["id"])
        first = next(subtree)
        key = first["id"]
        if key not in pool_slot_target(node).get("pool_id", []) and not any(
            key in row["target"].get("pool_id", []) for row in node["include"]
        ):
            node["include"].append({"target": {"pool_id": [key]}})
        yield first
        yield from subtree
