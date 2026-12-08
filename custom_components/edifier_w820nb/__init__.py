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

from bleak_retry_connector import (
    BleakClientWithServiceCache,
    close_stale_connections,
    establish_connection,
)

from homeassistant.core import HomeAssistant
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
                    CONNECT_ATTEMPTS, CONNECT_TIMEOUT_S)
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
        # GATT 连接串行锁：定时轮询与写命令/手动刷新共用防止并发建连
        # （耳机一次只接受一个 BLE 连接，并发连接会被静默丢弃导致双方超时）
        self._ble_lock = asyncio.Lock()
        self._last_seen: datetime | None = None
        self._last_refresh_req: datetime | None = None
        self._notified_low = False

    def _find_device(self):
        """大小写容错地取 connectable BLEDevice。

        habluetooth 以 service_info.address 原样为 key（MAC 通常大写），
        不做归一化；用户配置可能大小写不同，故逐个变体尝试。
        只返回 connectable=True 的设备：非 connectable 设备传给
        establish_connection 只会得到误导性的 GATT 错误，这里直接判不可达。
        """
        addr = self.address
        # 用有序列表（大写优先与 HA/habluetooth 存储形式一致），避免 set 无序
        variants = list(dict.fromkeys([addr.upper(), addr, addr.lower()]))
        for a in variants:
            if dev := async_ble_device_from_address(self.hass, a, connectable=True):
                return dev
        # connectable 拿不到时只做诊断日志，不返回设备
        # （ESPHome 代理需要开启 bluetooth_proxy 的 active GATT 连接，
        #  仅被动广播转发时设备可见但连不上）
        for a in variants:
            if async_ble_device_from_address(self.hass, a, connectable=False):
                _LOGGER.warning(
                    "耳机 %s 仅以非 connectable 形式可见：请确认 ESPHome 代理已开启 "
                    "bluetooth_proxy 的 active 连接（而非仅被动广播转发）", a)
                break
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
        # 设备自报 MAC 尾字节 bcba85f4（C8 命令回包亦证实为 ...BC:BA:85:F4）：
        # 若某条广播的 manufacturer data 尾部匹配但地址与配置不同，
        # 说明设备在用随机地址广播，直接采用广播地址（比配置值更可信）。
        try:
            mfg = getattr(info, "manufacturer_data", {}) or {}
            for _mid, payload in mfg.items():
                if bytes(payload).hex().lower().endswith("bcba85f4"):
                    if info.address.upper() != self.address.upper():
                        _LOGGER.info("按 mfg 尾字节认出设备地址变化 %s -> %s",
                                     self.address, info.address.upper())
                        self.address = info.address.upper()
                    break
        except Exception:  # noqa: BLE001 - 绝不让识别逻辑崩掉回调
            pass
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

        # 清理该地址的陈旧连接（GATT 连接失败的常见解法，HA 官方推荐做法）
        try:
            await close_stale_connections(dev)
        except Exception as e:  # noqa: BLE001
            _LOGGER.debug("清理陈旧连接失败（忽略）: %s", e)
        # 连接重试交给 bleak_retry_connector（内置 max_attempts=4），不在此重复嵌套
        return await self._read_once(dev)

    async def _read_once(self, dev) -> Status:
        async with self._ble_lock:  # B-lock: 串行化 GATT 并发连接
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache, dev, self.address,
                    max_attempts=CONNECT_ATTEMPTS, timeout=CONNECT_TIMEOUT_S,
                )
                try:
                    got = Status()
                    seen: set[int] = set()          # 已收到的应答 opcode
                    event = asyncio.Event()

                    def on_notify(_sender, data):
                        nonlocal got
                        raw = bytes(data)
                        # 只接受 BB 帧；取 payload[0] 作 opcode（应答回显请求码）
                        if len(raw) < 5 or raw[0] != 0xBB:
                            return
                        new = parse_notify(raw, got)
                        if new is got:
                            return  # 校验失败或未知 opcode：不记 seen、不唤醒
                        got = new
                        seen.add(raw[2])  # 按 opcode 判定到达，不依赖值变化
                        event.set()

                    await client.start_notify(NOTIFY_UUID, on_notify)
                    # 逐条发命令，等待"该命令对应的 opcode"到达（而非任意帧/值变化）
                    for cmd, want_op in EXPECTED.items():
                        if want_op in seen:            # 已收到（如聚合帧）则跳过
                            continue
                        event.clear()
                        await client.write_gatt_char(
                            WRITE_UUID, build_request(cmd), response=False)
                        try:
                            # 等到 event 被 set 且目标 opcode 确实已到
                            deadline = asyncio.get_running_loop().time() + NOTIFY_TIMEOUT_S
                            while want_op not in seen:
                                remaining = deadline - asyncio.get_running_loop().time()
                                if remaining <= 0:
                                    raise asyncio.TimeoutError
                                await asyncio.wait_for(event.wait(), remaining)
                                event.clear()
                        except asyncio.TimeoutError:
                            _LOGGER.debug("命令 %s(期望 opcode 0x%02x) 应答超时", cmd, want_op)
                    await client.stop_notify(NOTIFY_UUID)

                    if got.battery_pct is None:
                        # 连接成功但无有效应答：属协议/固件层问题，重试无意义
                        raise UpdateFailed("已连接但未收到有效应答（协议不匹配？）")
                    self.status = got
                    self._check_low_battery(got.battery_pct)
                    return got
                finally:
                    await client.disconnect()
            except UpdateFailed:
                raise
            except Exception as e:  # noqa: BLE001
                raise UpdateFailed(f"读取耳机失败: {e}") from e

    # ── 写命令（B7: 转成 HomeAssistantError）───────────────────────
    async def async_write_command(self, frame: bytes) -> None:
        dev = self._find_device()
        if dev is None:
            raise HomeAssistantError("耳机不可见，无法下发命令")
        async with self._ble_lock:  # B-lock: 串行化 GATT 并发连接
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache, dev, self.address,
                    max_attempts=CONNECT_ATTEMPTS, timeout=CONNECT_TIMEOUT_S,
                )
                try:
                    # 订阅后再写，收集应答用于确认设备已受理（不是盲等 0.5s）
                    ack = []
                    await client.start_notify(
                        NOTIFY_UUID, lambda _s, d: ack.append(bytes(d)))
                    await client.write_gatt_char(WRITE_UUID, frame, response=False)
                    for _ in range(10):
                        if ack:
                            break
                        await asyncio.sleep(0.1)
                    if not ack:
                        _LOGGER.warning("写命令已发送但未收到设备应答: %s", frame.hex())
                    await client.stop_notify(NOTIFY_UUID)
                finally:
                    await client.disconnect()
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
    address = entry.data[CONF_ADDRESS]   # 保留原样，由 _find_device 做大小写容错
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
