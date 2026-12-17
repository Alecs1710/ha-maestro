"""Exercise Home Assistant's actual groups, subscriptions and trigger validation in CI."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from homeassistant.core import HomeAssistant
from homeassistant.helpers.group import expand_entity_ids
from homeassistant.helpers.trigger import TriggerConfig
from homeassistant.helpers.trigger.descriptions import _load_triggers_file
from homeassistant.helpers.dispatcher import async_dispatcher_send
from custom_components.maestro.groups import DOMAINS, build
from custom_components.maestro.trigger import PoolTrigger
from custom_components.maestro.pools import Snapshot
from custom_components.maestro.const import DOMAIN, SIGNAL


async def check(root):
    hass = HomeAssistant(root)
    folder = Path("custom_components/maestro")
    assert "pool" in _load_triggers_file(SimpleNamespace(domain=DOMAIN, file_path=folder))
    for domain in DOMAINS:
        inner = build(hass, None, "inner", domain, "Inner", [domain + ".a"])
        outer = build(hass, None, "outer", domain, "Outer", [inner.entity_id])
        for entity in (inner, outer):
            entity.hass = hass
            entity.group.async_added_to_hass()
        assert expand_entity_ids(hass, [outer.entity_id]) == [domain + ".a"], domain
        for entity in (inner, outer):
            entity.group.async_will_remove_from_hass()

    config = await PoolTrigger.async_validate_complete_config(
        hass, {"platform": "maestro.pool", "options": {"pool": "desk", "slot": "power", "to": "on"}}
    )
    import probatio as vol

    for extra in ({"above": 0, "from": "off"}, {"below": 1, "to": "on"}, {"above": 5, "below": 4}):
        try:
            await PoolTrigger.async_validate_complete_config(
                hass, {"platform": "maestro.pool", "options": {"pool": "desk", **extra}}
            )
        except vol.Invalid:
            pass
        else:
            raise AssertionError(extra)
    trigger = PoolTrigger(hass, TriggerConfig(key="maestro.pool", options=config["options"]))

    def snapshot(key):
        return Snapshot([dict(id="desk", name="Desk", slots={"power": key})], [])

    hub = hass.data[DOMAIN] = SimpleNamespace(snapshot=snapshot("switch.a"))
    results = []

    async def action(payload, context):
        results.append(payload)

    detach = await trigger.async_attach_action(action, lambda data, desc: {**data, "id": "example"})
    for key in ["switch.a", "switch.b"]:
        hub.snapshot = snapshot(key)
        async_dispatcher_send(hass, SIGNAL)
        await hass.async_block_till_done()
        for source in ["switch.a", "switch.b"]:
            hass.states.async_set(source, "off")
            hass.states.async_set(source, "on")
        await hass.async_block_till_done()
    detach()
    assert [r["entity_id"] for r in results] == ["switch.a", "switch.b"], results
    assert results[1]["slots"] == {"power": "switch.b"}
    numeric = await PoolTrigger.async_validate_complete_config(
        hass, {"platform": "maestro.pool", "options": {"pool": "desk", "above": 5, "below": 10}}
    )
    hub.snapshot = Snapshot(
        [
            dict(id="desk", name="Desk", include=[{"target": {"pool_id": ["desk_audio"]}}]),
            dict(id="desk_audio", name="Audio", owner="desk", slots={"load": "sensor.load"}),
        ],
        [],
    )
    trigger = PoolTrigger(hass, TriggerConfig(key="maestro.pool", options=numeric["options"]))
    results.clear()
    detach = await trigger.async_attach_action(action, lambda data, desc: data)
    for value in ("4", "5", "6", "7", "10", "9"):
        hass.states.async_set("sensor.load", value)
    await hass.async_block_till_done()
    detach()
    assert [r["member"] for r in results] == ["desk_audio", "desk_audio"], results
    assert [r["to_state"].state for r in results] == ["6", "9"]
    print(f"Home Assistant expanded {len(DOMAINS)} group domains and fired both subscriptions.")


with TemporaryDirectory() as root:
    asyncio.run(check(root))
