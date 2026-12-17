import json
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import types
import unittest

package = types.ModuleType("pool_test")
package.__path__ = [str(Path(__file__).parents[1] / "custom_components/maestro")]
sys.modules["pool_test"] = package
from pool_test.store import Store
from pool_test.pools import Snapshot
from pool_test.model import normalize_pool, normalize_shape, validate_shape
from pool_test.migration import import_files, clash
from pool_test.watch import Watch

POOL = {
    "id": "living_lights",
    "name": "Living lights",
    "include": [{"target": {"area_id": ["living_room"]}, "only": ["light"]}],
    "exclude": [],
}


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "companion")
        self.store.ensure_folders()

    def test_inline_tree(self):
        save = self.store.save
        self.assertFalse(save("pool", dict(name="Shared", target={"entity_id": ["light.a"]}))[0])
        self.assertFalse(save("shape", dict(name="Options", slots=[dict(name="enabled", make="switch")]))[0])
        leaf = dict(name="Audio", id="room_desk_audio", shape="options", target={"pool_id": ["shared"]})
        desk = dict(name="Desk", id="room_desk", inline=[leaf])
        self.assertFalse(save("pool", dict(name="Room", inline=[desk]))[0])
        self.assertFalse(
            save(
                "pool",
                dict(
                    name="Amp",
                    id="room_desk_audio_amp",
                    owner=leaf["id"],
                    target={"entity_id": ["switch.amp"]},
                ),
            )[0]
        )
        snap = Snapshot(self.store.filled_pools(), [])
        self.assertEqual(snap.ids["room"], {"light.a", "switch.room_desk_audio_enabled", "switch.amp"})
        self.assertEqual(
            snap.summary("room_desk")["member_slots"],
            {"room_desk_audio": {"enabled": "switch.room_desk_audio_enabled"}},
        )
        self.assertEqual(
            snap.group("room", "switch", {("room_desk", "switch"): "switch.pool_room_desk"}),
            ["switch.pool_room_desk"],
        )
        self.assertEqual(
            snap.watches("room_desk", "enabled")["switch.room_desk_audio_enabled"][0][0], "room_desk_audio"
        )
        self.assertTrue(save("pool", dict(name="Loop", owner="room_desk", target={"pool_id": ["room"]}))[0])
        for inline in (False, True):
            self.assertFalse(self.store.convert(leaf["id"], "room_desk", inline))
            self.assertEqual((self.store.pools / "room_desk_audio.yaml").exists(), not inline)
            self.assertEqual(Snapshot(self.store.filled_pools(), []).ids, snap.ids)
        self.assertFalse(save("pool", dict(name="Other", target={"pool_id": ["shared"]}))[0])
        self.assertTrue(self.store.convert("shared", leaf["id"], True))

    def test_import(self):
        self.store.save("pool", POOL)
        self.store.save("shape", dict(name="Outlet", slots=[dict(name="mode", make="switch")]))
        base = self.store.base
        for rel in [
            "netdaemon/automations/Code.cs",
            "netdaemon/runtime/part/app.cs",
            "automations/example.yaml",
            "netdaemon/unrelated.txt",
        ]:
            f = base / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("example")
        model = {"pools": [{"id": "desk", "slots": {"mode": "switch.renamed"}}]}
        (base / "netdaemon/model.json").write_text(json.dumps(model))
        result = import_files(self.root)
        self.assertEqual(result["ids"]["linked:desk:mode"], "switch.renamed")
        self.assertEqual(result["moved"], ["automations", "runtime", "model.json"])
        dest = self.root / "maestro"
        for rel in ["pools/living_lights.yaml", "shapes/outlet.yaml"]:
            self.assertEqual((base / rel).read_bytes(), (dest / rel).read_bytes())
        self.assertTrue((base / "automations/example.yaml").exists())
        self.assertTrue((base / "netdaemon/unrelated.txt").exists())
        self.assertEqual((dest / "companion_backup/example.yaml").read_text(), "example")
        for rel in ["runtime/part/app.cs", "automations/Code.cs", "model.json"]:
            self.assertFalse((base / "netdaemon" / rel).exists())
            self.assertTrue((dest / "companion_backup/netdaemon" / rel).exists())
        self.assertEqual(result, import_files(self.root))
        (self.root / ".storage/maestro.importing").rename(self.root / ".storage/maestro.imported")
        self.assertIsNone(import_files(self.root))

    def test_clash(self):
        self.assertTrue(clash(types.SimpleNamespace(data={"companion": {}})))

    def test_backup_collision(self):
        for rel in ["companion/netdaemon/runtime", "maestro/companion_backup/netdaemon/runtime"]:
            (self.root / rel).mkdir(parents=True)
        with self.assertRaises(FileExistsError):
            import_files(self.root)
        self.assertTrue((self.root / "companion/netdaemon/runtime").exists())

    def test_linked(self):
        shape = dict(
            name="Outlet",
            slots=[
                dict(name="mode", make="select", options=["Auto", "Manual"], default="Auto"),
                dict(name="power", domain=["sensor"]),
            ],
        )
        self.assertFalse(self.store.save("shape", shape)[0])
        self.assertFalse(
            self.store.save("pool", dict(name="Desk", shape="outlet", slots={"power": "sensor.watts"}))[0]
        )
        self.assertEqual(self.store.filled_pools()[0]["slots"]["mode"], "select.desk_mode")
        self.store.linked_ids[("desk", "mode")] = "select.custom"
        self.assertEqual(self.store.filled_pools()[0]["slots"]["mode"], "select.custom")
        self.assertTrue(
            validate_shape(
                normalize_shape(dict(name="Bad", slots=[dict(name="limit", make="number", min=90, max=2)]))
            )
        )

    def test_member_of_adds_and_removes_the_pool_in_other_pools(self):
        self.store.save("pool", POOL)
        self.store.save(
            "pool", {"id": "house", "name": "House", "include": [{"target": {"floor_id": ["ground"]}}]}
        )
        self.store.save(
            "pool", {"id": "plugs", "name": "Plugs", "include": [{"target": {"label_id": ["plug"]}}]}
        )
        self.assertEqual(
            [],
            self.store.save("pool", {**POOL, "member_of": ["house", "plugs"]}, original_id="living_lights")[
                0
            ],
        )
        self.assertIn("living_lights", self.store.get("pool", "house")["include"][0]["target"]["pool_id"])
        self.assertEqual(
            ["house", "plugs"],
            next(p for p in self.store.list_pools() if p["id"] == "living_lights")["member_of"],
        )
        self.store.save("pool", {**POOL, "member_of": ["plugs"]}, original_id="living_lights")
        self.assertNotIn("pool_id", self.store.get("pool", "house")["include"][0]["target"])

    def test_a_pool_cannot_end_up_inside_itself(self):
        self.store.save("pool", POOL)
        self.store.save(
            "pool", {"id": "house", "name": "House", "include": [{"target": {"pool_id": ["living_lights"]}}]}
        )
        problems = self.store.save(
            "pool", {**POOL, "include": [{"target": {"pool_id": ["house"]}}]}, original_id="living_lights"
        )[0]
        self.assertIn("inside itself", problems[0])
        problems = self.store.save(
            "pool",
            {
                "id": "house",
                "name": "House",
                "include": [{"target": {"area_id": ["x"]}}],
                "member_of": ["house"],
            },
            original_id="house",
        )[0]
        self.assertIn("member of itself", problems[0])

    def test_older_pools_are_read_as_one_row(self):
        self.store.pools.mkdir(parents=True, exist_ok=True)
        (self.store.pools / "old.yaml").write_text(
            "id: old\nname: Old\ntarget: {area_id: [salon]}\ndomains: [light]\n"
        )
        self.assertEqual(
            [{"target": {"area_id": ["salon"]}, "only": ["light"]}], self.store.get("pool", "old")["include"]
        )

    def test_deleted_registry(self):
        from pool_test.migration import recover_deleted

        obj = types.SimpleNamespace
        uid = "linked:desk:mode"
        entry = obj(
            id="old", entity_id="select.renamed", platform="companion", domain="select", unique_id=uid
        )
        restored = obj(last_states_by_entity_registry_id={"old": obj(state=obj(state="Manual"))})
        linked = obj(previous={}, initial={})
        recover_deleted(obj(deleted_entities={"x": entry}), restored, {uid: "select"}, linked)
        self.assertEqual(linked.previous[uid], "select.renamed")
        self.assertEqual(linked.initial[uid], "Manual")


def pool(key, **target):
    return normalize_pool(dict(id=key, name=key, include=[dict(target=target)]))


class Resolution(unittest.TestCase):
    def setUp(self):
        self.a = pool("a", entity_id=["light.a", "light.b", "switch.a"])
        self.a["slots"] = {"mode": "select.mode"}
        self.b = pool("b", pool_id=["a"])
        self.groups = {("a", "light"): "light.renamed", ("a", "switch"): "switch.pool_a"}

    def test_nested_and_summary(self):
        snap = Snapshot([self.a, self.b], [])
        self.assertEqual(snap.group("b", "light", self.groups), ["light.renamed"])
        self.assertEqual(
            snap.summary("b"),
            dict(
                name="b",
                members=["a"],
                slots={},
                member_slots={"a": self.a["slots"]},
                entities=["light.a", "light.b", "select.mode", "switch.a"],
            ),
        )
        self.assertEqual(snap.watches("b", "mode"), {"select.mode": [("a", self.a["slots"])]})

    def test_exclusion(self):
        self.b["exclude"] = [{"target": {"entity_id": ["light.a"]}}]
        snap = Snapshot([self.a, self.b], [])
        self.assertEqual(snap.group("b", "light", self.groups), ["light.b"])
        self.assertEqual(snap.group("b", "switch", self.groups), ["switch.pool_a"])
        self.assertNotIn("light.a", snap.watches("b", None))

    def test_only_and_hidden(self):
        self.a = pool("a", floor_id=["ground"], label_id=["work"])
        self.b["include"][0]["only"] = ["light"]
        index = [
            ("light.a", None, None, "ground", set(), False),
            ("light.hidden", None, None, "ground", set(), True),
            ("light.b", None, None, None, {"work"}, False),
            ("switch.a", None, None, "ground", set(), False),
        ]
        self.assertEqual(Snapshot([self.a, self.b], index).ids["b"], {"light.a", "light.b"})

    def test_cycle(self):
        self.a["slots"] = {"ref": "pool:b"}
        snap = Snapshot([self.a, self.b], [])
        self.assertEqual(snap.group("b", "light", self.groups), ["light.a", "light.b"])


class Triggers(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.timers = []
        self.options = {"pool": "all"}

        def later(delay, func):
            self.assertEqual(delay, 3)
            self.timers.append(func)
            return lambda: self.timers.remove(func)

        self.watch = Watch(self.options, later, lambda data, ctx: self.events.append(data))
        self.watch.update({"switch.a": [("a", {"mode": "select.a"}), ("b", {})]})

    def change(self, a, b):
        def state(x):
            return None if x is None else types.SimpleNamespace(state=x, context=None, attributes={})

        self.watch.change("switch.a", state(a), state(b))

    def test_thresholds(self):
        self.options.update(above=2, below=5)
        self.watch.update({"switch.a": [("a", {})]})
        for a, b in [
            ("1", "2"),
            ("2", "3"),
            ("3", "4"),
            ("4", "5"),
            ("5", "bad"),
            ("bad", "4"),
            ("4", "unknown"),
            ("unknown", "3"),
        ]:
            self.change(a, b)
        self.assertEqual([x["to_state"].state for x in self.events], ["3", "4"])
        self.options.update(on_return=True)
        self.change("3", "unavailable")
        self.change("unavailable", "3")
        self.assertEqual(len(self.events), 3)

    def test_numeric_wait(self):
        self.options.update({"above": 0, "for": timedelta(seconds=3)})
        self.watch.update(self.watch.members)
        self.change("unknown", "1")
        self.change("1", "2")
        self.assertEqual(len(self.timers), 2)
        self.watch.update({"switch.a": [("b", {})]})
        self.assertEqual(len(self.timers), 1)
        self.change("2", "0")
        self.assertFalse(self.timers)
        self.change("0", "3")
        first = self.timers[0]
        self.change("3", "unavailable")
        self.assertFalse(self.timers)
        self.change("unavailable", "4")
        self.assertIsNot(first, self.timers[0])
        self.timers.pop()()
        self.assertEqual([e["member"] for e in self.events], ["b"])

    def test_numeric_attribute(self):
        self.options.update(attribute="temperature", below=0)
        self.watch.update(self.watch.members)
        state = lambda x: types.SimpleNamespace(state="on", context=None, attributes={"temperature": x})
        self.watch.change("switch.a", state(1), state(-1))
        self.assertEqual(len(self.events), 2)

    def test_shared(self):
        self.change("off", "on")
        self.assertEqual([x["member"] for x in self.events], ["a", "b"])
        self.assertEqual(self.events[0]["slots"]["mode"], "select.a")

    def test_for_and_membership(self):
        self.options.update({"for": timedelta(seconds=3), "to": "on"})
        self.change("off", "on")
        self.change("on", "off")
        self.assertFalse(self.timers)
        self.change("off", "on")
        self.watch.update({})
        self.assertFalse(self.timers)
        self.change("off", "on")
        self.assertFalse(self.events)
        self.watch.update({"switch.a": [("new", {})]})
        self.change("off", "on")
        self.timers.pop()()
        self.assertEqual(self.events[0]["member"], "new")

    def test_return(self):
        def members(events):
            return len(events) // 2  # switch.a belongs to two members

        # Without on_return: coming back different is a change, the same is not.
        self.change("off", "unavailable")
        self.change("unavailable", "on")
        self.assertEqual(members(self.events), 1)
        self.assertEqual(self.events[0]["from_state"].state, "off")
        self.change("on", "unknown")
        self.change("unknown", "on")
        self.assertEqual(members(self.events), 1)
        # Going away starts nothing by itself.
        self.change("on", "unavailable")
        self.assertEqual(members(self.events), 1)
        self.change("unavailable", "on")
        # With on_return: coming back counts even the same, and with nothing known from before.
        self.options["on_return"] = True
        self.change("on", "unavailable")
        self.change("unavailable", "on")
        self.assertEqual(members(self.events), 2)
        self.watch.last.clear()
        self.change(None, "on")
        self.assertEqual(members(self.events), 3)
        self.assertIsNone(self.events[-1]["from_state"])

    def test_return_filters(self):
        self.options.update({"from": "off", "to": "on"})
        self.change("on", "unavailable")
        self.change("unavailable", "off")  # back different, but not to "on"
        self.change("off", "unavailable")
        self.change("unavailable", "on")  # off -> on while away: matches
        self.assertEqual(len(self.events), 2)
        self.options.update({"to": "unavailable"})
        del self.options["from"]
        self.change("on", "unavailable")  # asked for explicitly
        self.assertEqual(len(self.events), 4)

    def test_a_wait_interrupted_by_a_dropout_starts_again(self):
        self.options.update({"for": timedelta(seconds=3), "from": "off", "to": "on"})
        self.change("off", "on")
        self.assertEqual(len(self.timers), 1)
        self.change("on", "unavailable")
        self.assertFalse(self.timers)
        self.change("unavailable", "on")  # back the same: the wait starts again
        self.assertEqual(len(self.timers), 1)
        self.timers.pop()()
        self.assertEqual(self.events[0]["from_state"].state, "off")

    def test_change(self):
        state = lambda x: types.SimpleNamespace(state=x, context=None, attributes={})
        self.watch.change("switch.a", state("off"), state("off"))
        self.assertFalse(self.events)
