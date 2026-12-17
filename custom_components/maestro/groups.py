"""Build HA's own aggregate entities and attach cross-platform service targets."""

from homeassistant.components.group.binary_sensor import BinarySensorGroup
from homeassistant.components.group.button import ButtonGroup
from homeassistant.components.group.calendar import CalendarGroup
from homeassistant.components.group.cover import CoverGroup
from homeassistant.components.group.event import EventGroup
from homeassistant.components.group.fan import FanGroup
from homeassistant.components.group.light import LightGroup
from homeassistant.components.group.lock import LockGroup
from homeassistant.components.group.media_player import MediaPlayerGroup
from homeassistant.components.group.notify import NotifyGroup
from homeassistant.components.group.sensor import SensorGroup
from homeassistant.components.group.switch import SwitchGroup
from homeassistant.components.group.valve import ValveGroup
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.group import GenericGroup

FACTORIES = {
    "binary_sensor": lambda uid, name, ids: BinarySensorGroup(uid, name, None, ids, False),
    "button": ButtonGroup,
    "calendar": CalendarGroup,
    "cover": CoverGroup,
    "event": EventGroup,
    "fan": FanGroup,
    "light": lambda *args: LightGroup(*args, False),
    "lock": LockGroup,
    "media_player": MediaPlayerGroup,
    "notify": NotifyGroup,
    "switch": lambda *args: SwitchGroup(*args, False),
    "valve": ValveGroup,
}
DOMAINS = {*FACTORIES, "sensor"}
PLATFORMS = sorted(DOMAINS | {"select", "number"})


class Summary(SensorEntity):
    _attr_should_poll = False
    _attr_icon = "mdi:group"

    def __init__(self, uid, name, data):
        self._attr_unique_id = uid
        self._attr_name = name
        self._attr_native_value = len(data["entities"])
        self._attr_extra_state_attributes = data


def build(hass, device, key, kind, name, data):
    uid = f"pool:{key}:{kind}"
    domain = "sensor" if kind == "summary" else kind
    suffix = "_mean" if kind == "sensor" else ""
    if kind == "summary":
        entity = Summary(uid, name, data)
    else:
        label = f"{name} {kind.replace('_', ' ')}"
        if kind == "sensor":
            entity = SensorGroup(hass, uid, label, data, True, "mean", None, None, None)
        else:
            entity = FACTORIES[kind](uid, label, data)
        entity.group = GenericGroup(entity, data)
    entity.entity_id = f"{domain}.pool_{key}{suffix}"
    entity.device_entry = device
    return entity
