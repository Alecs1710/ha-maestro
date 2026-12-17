"""Config flow: Maestro has nothing to configure, adding it is enough."""

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class MaestroConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Maestro once."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Maestro", data={})
        return self.async_show_form(step_id="user")
