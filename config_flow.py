"""Config flow for Neomow integration."""
from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.const import CONF_SCAN_INTERVAL

from .const import CONF_DEVICE_ID, CONF_USE_BETA, DEFAULT_SCAN_INTERVAL, DOMAIN

class NeomowConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Neomow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            scan_interval = user_input[CONF_SCAN_INTERVAL]
            use_beta = user_input[CONF_USE_BETA]
            
            # Check if already configured
            await self.async_set_unique_id(device_id)
            self._abort_if_unique_id_configured()
            
            return self.async_create_entry(
                title=f"Neomow {device_id}",
                data={
                    CONF_DEVICE_ID: device_id,
                    CONF_SCAN_INTERVAL: scan_interval,
                    CONF_USE_BETA: use_beta,
                }
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_DEVICE_ID): str,
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=DEFAULT_SCAN_INTERVAL
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=1)
                ),
                vol.Required(CONF_USE_BETA, default=False): bool,
            })
        ) 
