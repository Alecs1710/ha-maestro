from .const import DOMAIN
from .linked import register_set_value


async def async_setup_entry(hass, entry, async_add_entities):
    hass.data[DOMAIN].linked.platform_ready()
    register_set_value()
