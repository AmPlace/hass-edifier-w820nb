"""漫步者 W820NB 传感器实体。数据来自 coordinator 定时 GATT 查询。"""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DEFAULT_NAME, MAC_ADDRESS
from . import W820NbCoordinator

# ANC mode 编码（命令审计 L2 确认，docs/command-audit.md）：
# 01=正常 02=降噪 03=通透。真机读到的 mode=02 = 降噪。
MODES = {1: "Normal", 2: "ANC (降噪)", 3: "Ambient (通透)"}


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback):
    coord = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        W820Battery(coord), W820Anc(coord), W820Ambient(coord),
        W820Firmware(coord), W820Game(coord),
    ])


class _Base(CoordinatorEntity[W820NbCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coord):
        super().__init__(coord)

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, MAC_ADDRESS)}, "name": DEFAULT_NAME,
                "manufacturer": "Edifier", "model": "W820NB"}


class W820Battery(_Base):
    _attr_unique_id = "w820nb_battery"
    _attr_name = "Battery"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        return self.coordinator.data.battery_pct if self.coordinator.data else None


class W820Anc(_Base):
    _attr_unique_id = "w820nb_anc_mode"
    _attr_name = "ANC mode"

    @property
    def native_value(self):
        m = self.coordinator.data.anc_mode if self.coordinator.data else None
        return MODES.get(m, f"unknown({m})") if m is not None else None


class W820Ambient(_Base):
    _attr_unique_id = "w820nb_ambient"
    _attr_name = "Ambient level"

    @property
    def native_value(self):
        return self.coordinator.data.ambient if self.coordinator.data else None


class W820Firmware(_Base):
    _attr_unique_id = "w820nb_firmware"
    _attr_name = "Firmware"

    @property
    def native_value(self):
        return self.coordinator.data.firmware if self.coordinator.data else None


class W820Game(_Base):
    _attr_unique_id = "w820nb_game_mode"
    _attr_name = "Game mode"

    @property
    def native_value(self):
        g = self.coordinator.data.game_mode if self.coordinator.data else None
        return "on" if g else ("off" if g is False else None)
