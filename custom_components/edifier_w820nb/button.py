"""手动刷新按钮：立即触发一次 GATT 查询。"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, entity_unique_id


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback):
    async_add_entities([RefreshButton(hass.data[DOMAIN][entry.entry_id])])


class RefreshButton(CoordinatorEntity, ButtonEntity):
    _attr_has_entity_name = True
    
    _attr_name = "Refresh now"

    def __init__(self, coord):
        super().__init__(coord)
        self.coord = coord
        self._attr_unique_id = entity_unique_id(coord.address, 'refresh')

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, self.coord.address)},
                "name": "EDIFIER W820NB", "manufacturer": "Edifier", "model": "W820NB"}

    async def async_press(self) -> None:
        await self.coord.async_request_refresh()
