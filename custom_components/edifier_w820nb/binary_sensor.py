"""在线状态二元传感器：基于最近广播时间 + coordinator 连接结果。"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MAC_ADDRESS


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback):
    async_add_entities([OnlineSensor(hass.data[DOMAIN][entry.entry_id])])


class OnlineSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_unique_id = "w820nb_online"
    _attr_name = "Online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coord):
        self.coord = coord

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, MAC_ADDRESS)}}

    @property
    def is_on(self):
        # 广播在窗口内 且 最近一次查询成功
        return (not self.coord._is_offline()) and bool(self.coord.last_update_success)
