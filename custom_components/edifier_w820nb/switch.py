"""游戏模式开关——写命令，改易失配置，可逆。"""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, entity_unique_id
from .edifier_protocol import build_set_game


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback):
    async_add_entities([GameSwitch(hass.data[DOMAIN][entry.entry_id])])


class GameSwitch(CoordinatorEntity, SwitchEntity):
    _attr_has_entity_name = True
    
    _attr_name = "Game mode control"

    def __init__(self, coord):
        super().__init__(coord)
        self.coord = coord
        self._attr_unique_id = entity_unique_id(coord.address, 'game_switch')

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, self.coord.address)},
                "name": "EDIFIER W820NB", "manufacturer": "Edifier", "model": "W820NB"}

    @property
    def is_on(self):
        # 未知(None)时返回 None → HA 显示 unknown，而非误导为"关闭"
        if not self.coord.data:
            return None
        return self.coord.data.game_mode

    async def async_turn_on(self, **kwargs) -> None:
        await self.coord.async_write_command(build_set_game(True))

    async def async_turn_off(self, **kwargs) -> None:
        await self.coord.async_write_command(build_set_game(False))
