"""Synchronize pool devices, linked settings and group entities."""

import asyncio
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from .const import DOMAIN, SIGNAL
from .groups import build, DOMAINS
from .linked import LinkedEntities
from .pool_resolve import _index
from .pools import Snapshot
from .store import Store


class Hub:
    def __init__(self, hass, entry, folder):
        self.hass, self.entry = hass, entry
        self.store = Store(folder)
        self.linked = LinkedEntities(hass, self.store)
        self.lock = asyncio.Lock()
        self.snapshot = Snapshot([], [])
        self.active = {}
        self.timer = None
        self.closed = False

    @callback
    def changed(self, event):
        if not self.timer and not self.closed:
            self.timer = self.hass.loop.call_later(0.15, self.refresh)

    def refresh(self):
        self.timer = None
        self.hass.async_create_task(self.sync())

    async def sync(self, renamed=None):
        async with self.lock:
            if self.closed:
                return
            hass = self.hass
            devices, registry = dr.async_get(hass), er.async_get(hass)
            raw = await hass.async_add_executor_job(self.store.list_pools)
            known = {p["id"] for p in raw}
            pool_devices = {}
            for p in raw:
                key = p["id"]
                name = "Pool · " + p["name"]
                device = devices.async_get_or_create(
                    config_entry_id=self.entry.entry_id, identifiers={(DOMAIN, key)}, name=name
                )
                parent = pool_devices[p["owner"]].id if p.get("owner") else None
                if device.via_device_id != parent:
                    devices.async_update_device(device.id, via_device_id=parent)
                pool_devices[key] = device
            self.linked.devices = {k: v.id for k, v in pool_devices.items()}
            await self.linked.sync(renamed)
            pools = await hass.async_add_executor_job(self.store.filled_pools)
            snap = Snapshot(pools, _index(hass))
            # Suppress explicit references to Maestro aggregates too, including renamed ones.
            generated = {
                e.entity_id
                for e in registry.entities.values()
                if e.platform == DOMAIN and e.unique_id.startswith("pool:")
            }
            for ids in snap.ids.values():
                ids.difference_update(generated)
            registered = {}
            wanted = set()

            async def ensure(key, kind, data):
                pair = key, kind
                wanted.add(f"pool:{key}:{kind}")
                name = snap.pools[key]["name"]
                platform = self.linked.platforms["sensor" if kind == "summary" else kind]
                old = self.active.get(pair)
                if old:
                    entity, previous = old
                    if (
                        entity.entity_id in platform.entities
                        and platform.entities[entity.entity_id] is entity
                    ):
                        if previous == (name, data):
                            registered[pair] = entity.entity_id
                            return
                        if kind == "summary" and name == previous[0]:
                            entity._attr_extra_state_attributes = data
                            entity._attr_native_value = len(data["entities"])
                            entity.async_write_ha_state()
                            self.active[pair] = entity, (name, data)
                            return
                        await platform.async_remove_entity(entity.entity_id)
                entity = build(hass, pool_devices[key], key, kind, name, data)
                await platform.async_add_entities([entity])
                self.active[pair] = entity, (name, data)
                if entity.entity_id in platform.entities:
                    registered[pair] = entity.entity_id

            seen = set()

            async def add(key):
                if key in seen:
                    return
                seen.add(key)
                for child in snap.children(key):
                    await add(child)
                await ensure(key, "summary", snap.summary(key))
                for domain in sorted({e.partition(".")[0] for e in snap.ids[key]} & DOMAINS):
                    await ensure(key, domain, snap.group(key, domain, registered))

            for key in snap.pools:
                await add(key)
            for entry in list(registry.entities.values()):
                if (
                    entry.platform == DOMAIN
                    and entry.unique_id.startswith("pool:")
                    and entry.unique_id not in wanted
                ):
                    registry.async_remove(entry.entity_id)
            self.active = {pair: v for pair, v in self.active.items() if v[0].unique_id in wanted}
            for device in list(dr.async_entries_for_config_entry(devices, self.entry.entry_id)):
                if any(d == DOMAIN and k not in known for d, k in device.identifiers):
                    devices.async_update_device(device.id, remove_config_entry_id=self.entry.entry_id)
            self.snapshot = snap
            async_dispatcher_send(hass, SIGNAL)
