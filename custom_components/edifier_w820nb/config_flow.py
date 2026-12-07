"""Config flow + Options flow：填地址、UI 配置轮询间隔与低电量阈值。"""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_ADDRESS
from homeassistant.data_entry_flow import FlowResult

from .const import (DOMAIN, DEFAULT_NAME, MAC_ADDRESS, DEFAULT_INTERVAL,
                    DEFAULT_LOW_BATTERY, CONF_INTERVAL, CONF_LOW_BATTERY)


class W820NbFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> FlowResult:
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_ADDRESS].lower())
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=DEFAULT_NAME, data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS, default=MAC_ADDRESS): str}),
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return W820NbOptionsFlow()


class W820NbOptionsFlow(config_entries.OptionsFlow):
    """UI 调整轮询间隔/低电阈值，无需改代码。"""

    async def async_step_init(self, user_input=None) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        cur = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(CONF_INTERVAL, default=cur.get(CONF_INTERVAL, DEFAULT_INTERVAL)):
                    vol.All(vol.Coerce(int), vol.Range(min=10, max=3600)),
                vol.Optional(CONF_LOW_BATTERY, default=cur.get(CONF_LOW_BATTERY, DEFAULT_LOW_BATTERY)):
                    vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
            }),
        )
