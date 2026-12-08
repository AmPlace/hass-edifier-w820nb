"""在线状态二元传感器（B6: 用 coordinator 公开属性，不访问私有方法）。"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, entity_unique_id


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback):
    async_add_entities([OnlineSensor(hass.data[DOMAIN][entry.entry_id])])


class OnlineSensor(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    
    _attr_name = "Online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coord):
        super().__init__(coord)
        self.coord = coord
        self._attr_unique_id = entity_unique_id(coord.address, 'online')

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, self.coord.address)},
                "name": "EDIFIER W820NB", "manufacturer": "Edifier", "model": "W820NB"}

    @property
    def is_on(self):
        return self.coord.is_online and bool(self.coord.last_update_success)
