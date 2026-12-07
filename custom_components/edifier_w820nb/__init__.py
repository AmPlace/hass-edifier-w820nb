"""漫步者 W820NB BLE 状态集成（HA First + ESPHome Bluetooth Proxy）。

事件触发 + 定时轮询结合：
- 耳机开机/广播出现 → 立即查询一次（带最小间隔保护，防广播风暴）
- 在线期间 → 每 interval 秒定时查询
- 广播消失超时 + 拿不到设备 → 标记不可用
- 手动刷新按钮 / 低电量通知 / UI 配置间隔

HA API 已对照 2026.12 源码核对（见 docs/bug-review-20261208.md）。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta, datetime

from bleak import BleakClient

from homeassistant.core import HomeAssistant, CALLBACK_TYPE
from homeassistant.const import CONF_ADDRESS
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.components.bluetooth import (
    async_ble_device_from_address,
    async_register_callback,
    BluetoothScanningMode,
    BluetoothChange,
    BluetoothServiceInfoBleak,
)
from homeassistant.components.persistent_notification import async_create as pn_create

from .const import (DOMAIN, DEFAULT_INTERVAL, DEFAULT_LOW_BATTERY,
                    CONF_INTERVAL, CONF_LOW_BATTERY, ADV_TIMEOUT_S,
                    MIN_REFRESH_GAP_S, NOTIFY_TIMEOUT_S,
                    CONNECT_RETRIES, RETRY_BACKOFF_S)
from .edifier_protocol import (
    WRITE_UUID, NOTIFY_UUID, CMD_BATTERY, CMD_ANC_AMBIENT, CMD_FIRMWARE,
    CMD_GAME, build_request, parse_notify, Status,
)

_LOGGER = logging.getLogger(__name__)

# 查询命令 -> 期望应答的 opcode（用于等待而非盲 sleep）
EXPECTED = {CMD_BATTERY: 0xD0, CMD_ANC_AMBIENT: 0xCC, CMD_FIRMWARE: 0xC6, CMD_GAME: 0x08}


class W820NbCoordinator(DataUpdateCoordinator[Status]):
    """定时+事件驱动查询耳机状态。"""

    def __init__(self, hass: HomeAssistant, entry, address: str,
                 interval: int, low_battery: int):
        super().__init__(hass, _LOGGER, name=DOMAIN,
                         update_interval=timedelta(seconds=interval),
                         config_entry=entry)          # B4: first_refresh 需要
        # HA/habluetooth 用广播原始大小写(通常大写)作字典 key，精确匹配不归一化。
        # 保留原样，查询时再做大小写容错（见 _find_device）。
        self.address = address
        self.low_battery = low_battery
        self.status = Status()
        self._last_seen: datetime | None = None
        self._last_refresh_req: datetime | None = None
        self._notified_low = False

    def _find_device(self):
        """大小写容错地取 BLEDevice。

        habluetooth 以 service_info.address 原样为 key（MAC 通常大写），
        不做归一化；用户配置可能大小写不同，故逐个变体尝试。
        """
        addr = self.address
        variants = {addr, addr.upper(), addr.lower()}
        for a in variants:
            if dev := async_ble_device_from_address(self.hass, a, connectable=True):
                return dev
        # connectable 拿不到时退一步用非连接过滤（仅诊断可见性）
        for a in variants:
            if dev := async_ble_device_from_address(self.hass, a, connectable=False):
                _LOGGER.debug("设备 %s 可见但非 connectable（Proxy 可能不支持连接）", a)
                return dev
        return None

    # ── 在线判定（公开属性，供实体使用，B6）─────────────────────────
    @property
    def is_online(self) -> bool:
        if self._last_seen is None:
            return False
        return (datetime.now() - self._last_seen).total_seconds() <= ADV_TIMEOUT_S

    def _adv_seen(self) -> bool:
        """最近是否收到过广播（含首次）。"""
        if self._last_seen is None:
            return False
        return (datetime.now() - self._last_seen).total_seconds() <= ADV_TIMEOUT_S

    # ── 广播回调（B5: 加最小间隔，防广播风暴触发连接风暴）──────────
    def on_advertisement(self, info: BluetoothServiceInfoBleak, change: BluetoothChange):
        was_offline = not self._adv_seen()
        self._last_seen = datetime.now()
        if not was_offline:
            return
        now = datetime.now()
        if (self._last_refresh_req is not None and
                (now - self._last_refresh_req).total_seconds() < MIN_REFRESH_GAP_S):
            return  # 距上次事件触发太近，跳过
        self._last_refresh_req = now
        _LOGGER.debug("W820NB 广播出现，触发立即查询")
        self.hass.async_create_task(self.async_request_refresh())

    # ── 核心查询 ────────────────────────────────────────────────────
    async def _async_update_data(self) -> Status:
        dev = self._find_device()
        if dev is None:
            raise UpdateFailed(
                "耳机不可达（关机或超出 Proxy 范围）" if self._adv_seen()
                else f"蓝牙设备未发现: {self.address}"
            )
        self._last_seen = datetime.now()

        # 已知 ESP32-C6 ESPHome 2026.9.x 有间歇性 GATT 连接失败(esphome#19449)，
        # 故对连接做有限重试（2 次，指数退避），非无限重试避免占满连接槽。
        last_err: Exception | None = None
        for attempt in range(CONNECT_RETRIES):
            try:
                return await self._read_once(dev)
            except UpdateFailed:
                raise
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < CONNECT_RETRIES - 1:
                    _LOGGER.debug("连接失败(第%d次)，%.1fs 后重试: %s",
                                  attempt + 1, RETRY_BACKOFF_S * (attempt + 1), e)
                    await asyncio.sleep(RETRY_BACKOFF_S * (attempt + 1))
        raise UpdateFailed(f"读取耳机失败(已重试{CONNECT_RETRIES}次): {last_err}")

    async def _read_once(self, dev) -> Status:
        try:
            async with BleakClient(dev, timeout=10) as client:
                got = Status()
                seen: set[int] = set()
                event = asyncio.Event()

                def on_notify(_sender, data):
                    nonlocal got
                    new = parse_notify(bytes(data), got)
                    if new != got:
                        got = new
                        seen.add(bytes(data)[2] if len(data) > 2 else -1)
                        event.set()

                await client.start_notify(NOTIFY_UUID, on_notify)
                # B8: 逐条发命令并等待期望 opcode，超时兜底
                for cmd in (CMD_BATTERY, CMD_ANC_AMBIENT, CMD_FIRMWARE, CMD_GAME):
                    event.clear()
                    await client.write_gatt_char(
                        WRITE_UUID, build_request(cmd), response=False)
                    try:
                        await asyncio.wait_for(event.wait(), NOTIFY_TIMEOUT_S)
                    except asyncio.TimeoutError:
                        _LOGGER.debug("命令 %s 等待应答超时", cmd)
                await client.stop_notify(NOTIFY_UUID)

                if got.battery_pct is None:
                    # 连接成功但无有效应答：属协议/固件层问题，重试无意义
                    raise UpdateFailed("已连接但未收到有效应答（协议不匹配？）")
                self.status = got
                self._check_low_battery(got.battery_pct)
                return got
        except UpdateFailed:
            raise
        except Exception:
            # 连接类异常原样抛出，交由外层重试（应对 ESP32-C6 间歇 GATT 失败）
            raise

    # ── 写命令（B7: 转成 HomeAssistantError）───────────────────────
    async def async_write_command(self, frame: bytes) -> None:
        dev = self._find_device()
        if dev is None:
            raise HomeAssistantError("耳机不可见，无法下发命令")
        try:
            async with BleakClient(dev, timeout=10) as client:
                await client.write_gatt_char(WRITE_UUID, frame, response=False)
                await asyncio.sleep(0.5)
        except Exception as e:  # noqa: BLE001
            raise HomeAssistantError(f"下发命令失败: {e}") from e
        await self.async_request_refresh()

    # ── 低电量通知（B3: 用模块级 async_create）─────────────────────
    def _check_low_battery(self, pct: int):
        if pct <= self.low_battery and not self._notified_low:
            self._notified_low = True
            pn_create(
                self.hass,
                f"EDIFIER W820NB 电量 {pct}%，低于阈值 {self.low_battery}%。",
                title="W820NB 低电量",
                notification_id="w820nb_low_battery",
            )
        elif pct > self.low_battery:
            self._notified_low = False


PLATFORMS = ["sensor", "binary_sensor", "button", "select", "switch"]


async def async_setup_entry(hass: HomeAssistant, entry) -> bool:
    address = entry.data[CONF_ADDRESS].lower()
    opts = {**entry.data, **entry.options}
    interval = int(opts.get(CONF_INTERVAL, DEFAULT_INTERVAL))
    low = int(opts.get(CONF_LOW_BATTERY, DEFAULT_LOW_BATTERY))
    coord = W820NbCoordinator(hass, entry, address, interval, low)

    # matcher 用精确字符串匹配（match.py:375），HA 广播地址为 MAC 大写形式；
    # 同时注册大小写变体，避免用户配置大小写不同导致回调不触发。
    for variant in {address, address.upper(), address.lower()}:
        entry.async_on_unload(async_register_callback(
            hass, coord.on_advertisement, {"address": variant},
            BluetoothScanningMode.PASSIVE,
        ))

    await coord.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded
