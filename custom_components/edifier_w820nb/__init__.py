"""漫步者 W820NB BLE 状态集成（HA First + ESPHome Bluetooth Proxy）。

事件触发 + 定时轮询结合：
- 耳机开机/广播出现 → 立即查询一次（async_request_refresh，自动节流）
- 在线期间 → 每 interval 秒定时查询
- 广播消失超时 + 连接失败 → 标记不可用（coordinator 失败态），停止无谓连接
- 手动刷新按钮 / 低电量通知 / UI 配置间隔

⚠️ 离线未实测 HA API；核对点见 README。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta, datetime

from bleak import BleakClient

from homeassistant.core import HomeAssistant, CALLBACK_TYPE
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.components.bluetooth import (
    async_ble_device_from_address,
    async_register_callback,
    BluetoothScanningMode,
    BluetoothChange,
    BluetoothServiceInfoBleak,
)

from .const import (DOMAIN, DEFAULT_NAME, DEFAULT_INTERVAL, DEFAULT_LOW_BATTERY,
                    CONF_INTERVAL, CONF_LOW_BATTERY, ADV_TIMEOUT_S)
from .edifier_protocol import (
    WRITE_UUID, NOTIFY_UUID, CMD_BATTERY, CMD_ANC_AMBIENT, CMD_FIRMWARE,
    CMD_GAME, build_request, parse_notify, Status,
)

_LOGGER = logging.getLogger(__name__)


class W820NbCoordinator(DataUpdateCoordinator[Status]):
    """定时+事件驱动查询耳机状态，带广播在线判定。"""

    def __init__(self, hass: HomeAssistant, address: str, interval: int, low_battery: int):
        super().__init__(hass, _LOGGER, name=DOMAIN,
                         update_interval=timedelta(seconds=interval))
        self.address = address.lower()
        self.low_battery = low_battery
        self.status = Status()
        self._last_seen: datetime | None = None
        self._notified_low = False

    def on_advertisement(self, info: BluetoothServiceInfoBleak, change: BluetoothChange):
        """Proxy 转发广播回调：记录在线时间，设备首次出现时立即刷新。"""
        was_offline = self._is_offline()
        self._last_seen = datetime.now()
        if was_offline:
            _LOGGER.info("W820NB 广播出现，立即查询")
            self.hass.async_create_task(self.async_request_refresh())

    def _is_offline(self) -> bool:
        # 从未见过广播(None)时不可预判离线——首次刷新早于广播到达，交给连接逻辑判断
        if self._last_seen is None:
            return False
        return (datetime.now() - self._last_seen).total_seconds() > ADV_TIMEOUT_S

    async def _async_update_data(self) -> Status:
        # 以"能否拿到 BLE 设备"为在线权威判据，不依赖广播回调时序
        dev = async_ble_device_from_address(self.hass, self.address, connectable=True)
        if dev is None:
            # 拿不到设备：若曾见过且已超时则判定关机，否则视为暂不可达
            raise UpdateFailed(
                "耳机不可达（关机或超出 Proxy 范围）" if self._is_offline()
                else f"蓝牙设备未发现: {self.address}"
            )
        # 设备可见即在线，刷新在线时间戳
        self._last_seen = datetime.now()
        try:
            async with BleakClient(dev, timeout=10) as client:
                got = Status()

                def on_notify(_sender, data):
                    nonlocal got
                    got = parse_notify(bytes(data), got)

                await client.start_notify(NOTIFY_UUID, on_notify)
                for cmd in (CMD_BATTERY, CMD_ANC_AMBIENT, CMD_FIRMWARE, CMD_GAME):
                    await client.write_gatt_char(WRITE_UUID, build_request(cmd), response=False)
                    await asyncio.sleep(0.4)
                await client.stop_notify(NOTIFY_UUID)
                if got.battery_pct is None:
                    raise UpdateFailed("未收到有效应答")
                self.status = got
                self._check_low_battery(got.battery_pct)
                return got
        except UpdateFailed:
            raise
        except Exception as e:  # noqa: BLE001
            raise UpdateFailed(f"读取耳机失败: {e}") from e

    async def async_write_command(self, frame: bytes) -> None:
        """发一条写命令并读回状态验证。写后刷新实体。"""
        dev = async_ble_device_from_address(self.hass, self.address, connectable=True)
        if dev is None:
            raise RuntimeError("设备不可见")
        async with BleakClient(dev, timeout=10) as client:
            await client.start_notify(NOTIFY_UUID, lambda s, d: None)
            await client.write_gatt_char(WRITE_UUID, frame, response=False)
            await asyncio.sleep(0.5)
            await client.stop_notify(NOTIFY_UUID)
        await self.async_request_refresh()

    def _check_low_battery(self, pct: int):
        """低电量通知：低于阈值发一次，恢复后复位。"""
        if pct <= self.low_battery and not self._notified_low:
            self._notified_low = True
            self.hass.components.persistent_notification.async_create(
                f"EDIFIER W820NB 电量 {pct}%，低于阈值 {self.low_battery}%。",
                title="W820NB 低电量", notification_id="w820nb_low_battery")
        elif pct > self.low_battery:
            self._notified_low = False


async def async_setup_entry(hass: HomeAssistant, entry) -> bool:
    address = entry.data[CONF_ADDRESS].lower()
    opts = {**entry.data, **entry.options}
    interval = int(opts.get(CONF_INTERVAL, DEFAULT_INTERVAL))
    low = int(opts.get(CONF_LOW_BATTERY, DEFAULT_LOW_BATTERY))
    coord = W820NbCoordinator(hass, address, interval, low)

    # HA 2026.12 签名: async_register_callback(hass, callback, match_dict, mode)
    # match_dict 字段名为 "address"（match.py:40）；mode 必填（api.py:143）
    unsub: CALLBACK_TYPE = async_register_callback(
        hass, coord.on_advertisement, {"address": address}, BluetoothScanningMode.PASSIVE,
    )
    entry.async_on_unload(unsub)
    await coord.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor", "binary_sensor", "button", "select", "switch"])
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry) -> bool:
    return await hass.config_entries.async_unload_platforms(
        entry, ["sensor", "binary_sensor", "button", "select", "switch"])
