from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    hass.data[DOMAIN].linked.platform_ready()
