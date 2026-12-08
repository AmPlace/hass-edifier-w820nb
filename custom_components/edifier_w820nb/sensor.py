"""漫步者 W820NB 传感器实体。数据来自 coordinator 定时 GATT 查询。"""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DEFAULT_NAME, entity_unique_id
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

    _uid_key = "unknown"

    def __init__(self, coord):
        super().__init__(coord)
        self._attr_unique_id = entity_unique_id(coord.address, self._uid_key)

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, self.coordinator.address)},
                "name": DEFAULT_NAME, "manufacturer": "Edifier", "model": "W820NB"}


class W820Battery(_Base):
    _uid_key = "battery"
    _attr_name = "Battery"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        return self.coordinator.data.battery_pct if self.coordinator.data else None


class W820Anc(_Base):
    _uid_key = "anc_mode"
    _attr_name = "ANC mode"
    _attr_icon = "mdi:headphones"

    @property
    def native_value(self):
        m = self.coordinator.data.anc_mode if self.coordinator.data else None
        # 未知编码返回 None（不写 "unknown(x)" 字符串，避免污染状态历史）
        return MODES.get(m) if m is not None else None

    @property
    def extra_state_attributes(self):
        # 原始编码保留在属性里，便于诊断
        m = self.coordinator.data.anc_mode if self.coordinator.data else None
        return {"raw_mode": m} if m is not None else {}


class W820Ambient(_Base):
    _uid_key = "ambient"
    _attr_name = "Ambient level"
    _attr_icon = "mdi:ear-hearing"

    @property
    def native_value(self):
        return self.coordinator.data.ambient if self.coordinator.data else None


class W820Firmware(_Base):
    _uid_key = "firmware"
    _attr_name = "Firmware"
    _attr_icon = "mdi:chip"

    @property
    def native_value(self):
        return self.coordinator.data.firmware if self.coordinator.data else None


class W820Game(_Base):
    _uid_key = "game_mode"
    _attr_name = "Game mode"
    _attr_icon = "mdi:gamepad-variant"

    @property
    def native_value(self):
        g = self.coordinator.data.game_mode if self.coordinator.data else None
        return "on" if g else ("off" if g is False else None)
