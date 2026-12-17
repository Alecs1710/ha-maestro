"""One-time Companion import. Never write into source YAML or HA storage files."""

import json
import os
from pathlib import Path
import shutil

from .const import DOMAIN


def clash(hass):
    return (
        "companion" in hass.data
        or "companion" in hass.config.components
        or any(e.disabled_by is None for e in hass.config_entries.async_entries("companion"))
    )


def import_files(root):
    storage = root / ".storage"
    storage.mkdir(exist_ok=True)
    done = storage / "maestro.imported"
    pending = storage / "maestro.importing"
    source, dest = root / "companion", root / DOMAIN
    backup = dest / "companion_backup"
    deployed = source / "netdaemon"
    if done.exists():
        return None
    if not pending.exists():
        if any(p for k in ("pools", "shapes") for p in (dest / k).glob("*.yaml")):
            done.write_text('{"skipped":true}', encoding="utf8")
            return None
        pending.write_text("{}", encoding="utf8")
    report = {"moved": [], "ids": {}}
    for folder in ("pools", "shapes", "automations"):
        target = backup if folder == "automations" else dest / folder
        files = [p for p in (source / folder).glob("*.yaml") if not p.is_symlink()]
        report[folder] = len(files)
        for file in files:
            target.mkdir(parents=True, exist_ok=True)
            out = target / file.name
            if out.exists() and out.read_bytes() != file.read_bytes():
                raise FileExistsError(out)
            if not out.exists():
                temp = out.with_suffix(".yaml.tmp")
                shutil.copyfile(file, temp)
                temp.replace(out)

    archived = backup / "netdaemon"
    model = deployed / "model.json"
    if not model.exists():
        model = archived / "model.json"
    if model.is_file():
        try:
            for pool in json.loads(model.read_text(encoding="utf8")).get("pools", []):
                for name, value in pool.get("slots", {}).items():
                    report["ids"][f"linked:{pool['id']}:{name}"] = value
        except (ValueError, KeyError, AttributeError):
            report["model_error"] = True
    # Companion owns these two source trees. Leave unrelated add-on files alone.
    for name in ("automations", "runtime", "model.json"):
        src, dst = deployed / name, archived / name
        if src.exists():
            if src.is_symlink() or deployed.is_symlink() or dst.exists():
                raise FileExistsError(f"Cannot safely archive {src} to {dst}")
            archived.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
        if dst.exists():
            report["moved"].append(name)
    pending.write_text(json.dumps(report), encoding="utf8")
    return report


async def stop_loaded(hass):
    """Stop only a V6 add-on dedicated to Companion's source directory."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    import aiohttp

    host, token = os.getenv("SUPERVISOR"), os.getenv("SUPERVISOR_TOKEN")
    warning = "Could not verify shutdown. Stop the Companion NetDaemon instance before enabling replacements."
    if not host or not token:
        return warning
    session = async_get_clientsession(hass)

    async def request(path, method="GET"):
        async with session.request(
            method,
            f"http://{host}/addons{path}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=aiohttp.ClientTimeout(total=30),
        ) as response:
            response.raise_for_status()
            body = await response.json()
            if body.get("result") != "ok":
                raise ValueError("Supervisor request failed")
            return body.get("data", {})

    try:
        for addon in (await request(""))["addons"]:
            slug = addon["slug"]
            if not slug.endswith("netdaemon6"):
                continue
            info = await request(f"/{slug}/info")
            opts = info["options"]
            if opts.get("app_config_folder") == "/config/companion/netdaemon" and not opts.get(
                "app_assembly"
            ):
                if info["state"] == "started":
                    await request(f"/{slug}/stop", "POST")
                    return f"Stopped {slug}."
                return f"{slug} was not running."
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError):
        return warning
    return warning


def recover_deleted(registry, restored, kinds, linked):
    """Match only Companion settings, including the registry IDs retained after removal."""
    for e in registry.deleted_entities.values():
        if e.platform != "companion" or kinds.get(e.unique_id) != e.domain:
            continue
        linked.previous[e.unique_id] = e.entity_id
        saved = restored.last_states_by_entity_registry_id.get(e.id)
        if saved is None:
            saved = restored.last_states_by_entity_id.get(e.entity_id)
        if saved:
            linked.initial[e.unique_id] = saved.state.state


async def migrate(hass, entry, hub):
    from homeassistant.components import persistent_notification
    from homeassistant.helpers import entity_registry as er, restore_state

    root = Path(hass.config.path())
    report = await hass.async_add_executor_job(import_files, root)
    if report is None:
        return
    registry = er.async_get(hass)
    wanted, _ = await hass.async_add_executor_job(hub.store.linked_entities)
    kinds = {f"linked:{w['pool']}:{w['slot']['name']}": w["slot"]["make"] for w in wanted}
    hub.linked.previous = {
        uid: value
        for uid, value in report["ids"].items()
        if uid in kinds and isinstance(value, str) and value.startswith(kinds[uid] + ".")
    }
    recover_deleted(registry, restore_state.async_get(hass), kinds, hub.linked)
    for e in list(registry.entities.values()):
        if e.platform == "companion" and kinds.get(e.unique_id) == e.domain:
            registry.async_update_entity_platform(
                e.entity_id, DOMAIN, new_config_entry_id=entry.entry_id, new_device_id=None
            )
    status = await stop_loaded(hass) if report["moved"] else ""
    if any(report[k] for k in ("pools", "shapes", "automations", "moved")):
        message = (
            f"Imported {report['pools']} pools, {report['shapes']} blueprints and {len(kinds)} settings. "
            f"Copied {report['automations']} automation files to maestro/companion_backup/. "
        )
        if report["moved"]:
            message += (
                "Moved "
                + ", ".join(report["moved"])
                + " from companion/netdaemon/ to maestro/companion_backup/netdaemon/. "
                + status
            )
        if report.get("model_error"):
            message += " The deployed model could not be read. Check renamed settings."
        persistent_notification.async_create(hass, message, title="Maestro", notification_id="maestro_import")
    return True


def finish(root):
    storage = root / ".storage"
    (storage / "maestro.importing").replace(storage / "maestro.imported")
