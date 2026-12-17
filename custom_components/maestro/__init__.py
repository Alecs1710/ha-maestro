"""Maestro native Home Assistant pools."""

from pathlib import Path
import probatio as vol
from homeassistant.components import frontend, websocket_api as ws
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import migration, model, rigo
from .const import DOMAIN, SIGNAL
from .groups import PLATFORMS
from .hub import Hub
from .pool_resolve import _index, resolve_pool


async def async_setup_entry(hass, entry):
    if migration.clash(hass):
        ir.async_create_issue(
            hass,
            DOMAIN,
            "companion",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="companion",
        )
        return True
    ir.async_delete_issue(hass, DOMAIN, "companion")
    hub = Hub(hass, entry, Path(hass.config.path(DOMAIN)))
    imported = await migration.migrate(hass, entry, hub)
    await hass.async_add_executor_job(hub.store.ensure_folders)
    hass.data[DOMAIN] = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await hub.sync()
    if imported:
        await hass.async_add_executor_job(migration.finish, hub.store.base.parent)
    for registry in ("entity", "device", "area", "floor", "label"):
        entry.async_on_unload(hass.bus.async_listen(f"{registry}_registry_updated", hub.changed))
    if not hass.data.get("maestro_ws"):
        rigo.register_ws_commands(hass, command)
        hass.data["maestro_ws"] = True
    await rigo.async_register_panel(
        hass,
        folder=Path(__file__).parent / "frontend",
        static_url="/maestro_static",
        module="maestro-panel.js",
        url_path=DOMAIN,
        element="maestro-panel",
        title="Maestro",
        icon="mdi:group",
    )
    return True


async def async_unload_entry(hass, entry):
    if not (hub := hass.data.get(DOMAIN)):
        ir.async_delete_issue(hass, DOMAIN, "companion")
        return True
    async with hub.lock:
        if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
            return False
        hub.closed = True
        if hub.timer:
            hub.timer.cancel()
        hass.data.pop(DOMAIN)
        async_dispatcher_send(hass, SIGNAL)
        frontend.async_remove_panel(hass, DOMAIN)
        hass.services.async_remove(DOMAIN, "set_value")
    return True


@ws.websocket_command(
    {
        vol.Required("type"): "maestro/pools",
        vol.Required("action"): vol.In(["list", "save", "delete", "preview", "inline", "promote"]),
        vol.Optional("kind", default="pool"): vol.In(["pool", "shape"]),
        vol.Optional("item"): dict,
        vol.Optional("original"): str,
    }
)
@ws.require_admin
@ws.async_response
async def command(hass, connection, msg):
    hub = hass.data.get(DOMAIN)
    if not hub:
        connection.send_error(msg["id"], "unavailable", "Maestro is not loaded")
        return
    store, action, kind = hub.store, msg["action"], msg["kind"]
    original = msg.get("original")
    item = msg.get("item", {})
    run = hass.async_add_executor_job
    renamed = None
    async with hub.lock:
        if action == "list":
            result = await run(
                lambda: dict(pools=store.add_linked(store.list_pools()), shapes=store.list_shapes())
            )
            result["groups"] = {
                k: {kind: entity.entity_id for (pid, kind), (entity, _) in hub.active.items() if pid == k}
                for k in hub.snapshot.pools
            }
            result["members"] = {k: sorted(ids) for k, ids in hub.snapshot.ids.items()}
        elif action in ("inline", "promote"):
            result = {"problems": await run(store.convert, original, item.get("parent"), action == "inline")}
        elif action == "preview":
            pool = model.normalize_pool(item)
            shapes = await run(store._shapes_map)
            pool = model.fill_linked(pool, shapes, store.linked_ids)
            result = sorted(
                resolve_pool(hass, pool, hub.snapshot.pools, _index(hass), frozenset({pool["id"]}))
            )
        elif action == "save":
            problems, saved = await run(store.save, kind, item, original)
            if kind == "pool" and original and original != saved["id"]:
                renamed = original, saved["id"]
            result = {"problems": problems}
        else:
            result = {"problems": await run(store.delete, kind, original)}
    if action in ("save", "delete", "inline", "promote") and not result["problems"]:
        await hub.sync(renamed)
    connection.send_result(msg["id"], result)
