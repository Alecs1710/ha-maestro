"""Native Maestro pool trigger."""

from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.trigger import Trigger
import probatio as vol

from .const import DOMAIN, SIGNAL
from .watch import Watch

OPTIONS = vol.Schema(
    {
        vol.Required("pool"): cv.string,
        vol.Optional("slot"): cv.string,
        vol.Optional("attribute"): cv.string,
        vol.Optional("from"): cv.string,
        vol.Optional("to"): cv.string,
        vol.Optional("for"): cv.positive_time_period,
        vol.Optional("on_return"): cv.boolean,
    }
)


class PoolTrigger(Trigger):
    @classmethod
    async def async_validate_complete_config(cls, hass, config):
        config = dict(config)
        options = dict(config.get("options") or {})
        for key in ("pool", "slot", "attribute", "from", "to", "for", "on_return"):
            if key in config:
                options[key] = config.pop(key)
        config["options"] = options
        return await super().async_validate_complete_config(hass, config)

    @classmethod
    async def async_validate_config(cls, hass, config):
        return {"options": OPTIONS(config.get("options", {}))}

    def __init__(self, hass, config):
        super().__init__(hass, config)
        self.options = config.options

    async def async_attach_runner(self, run_action, did_not_trigger=None):
        hass = self._hass

        def fire(payload, context):
            run_action(payload, f"Pool {payload['pool']} changed on {payload['entity_id']}", context)

        watch = Watch(self.options, lambda delay, f: hass.loop.call_later(delay, f).cancel, fire)
        unsubscribe = None

        @callback
        def changed(event):
            data = event.data
            watch.change(data["entity_id"], data["old_state"], data["new_state"])

        @callback
        def refresh():
            nonlocal unsubscribe
            hub = hass.data.get(DOMAIN)
            members = hub.snapshot.watches(self.options["pool"], self.options.get("slot")) if hub else {}
            if members.keys() != watch.members.keys():
                if unsubscribe:
                    unsubscribe()
                unsubscribe = (
                    async_track_state_change_event(hass, list(members), changed) if members else None
                )
            watch.update(members)

        refresh()
        disconnect = async_dispatcher_connect(hass, SIGNAL, refresh)

        @callback
        def detach():
            disconnect()
            if unsubscribe:
                unsubscribe()
            watch.update({})

        return detach


async def async_get_triggers(hass):
    return {"pool": PoolTrigger}
