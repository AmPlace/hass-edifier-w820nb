"""ANC 模式选择（正常/降噪/通透）——写命令，改易失配置，可逆。"""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, entity_unique_id
from .edifier_protocol import (build_set_anc, ANC_NORMAL, ANC_NOISE_CANCEL,
                               ANC_AMBIENT)

OPTION_TO_MODE = {"Normal": ANC_NORMAL, "ANC": ANC_NOISE_CANCEL, "Ambient": ANC_AMBIENT}
MODE_TO_OPTION = {v: k for k, v in OPTION_TO_MODE.items()}


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback):
    async_add_entities([AncSelect(hass.data[DOMAIN][entry.entry_id])])


class AncSelect(CoordinatorEntity, SelectEntity):
    _attr_has_entity_name = True
    
    _attr_name = "ANC mode control"
    _attr_options = list(OPTION_TO_MODE)

    def __init__(self, coord):
        super().__init__(coord)
        self.coord = coord
        self._attr_unique_id = entity_unique_id(coord.address, 'anc_select')

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, self.coord.address)},
                "name": "EDIFIER W820NB", "manufacturer": "Edifier", "model": "W820NB"}

    @property
    def current_option(self):
        m = self.coord.data.anc_mode if self.coord.data else None
        return MODE_TO_OPTION.get(m)

    async def async_select_option(self, option: str) -> None:
        if option not in OPTION_TO_MODE:
            return
        await self.coord.async_write_command(build_set_anc(OPTION_TO_MODE[option]))
