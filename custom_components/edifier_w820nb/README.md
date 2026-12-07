# EDIFIER W820NB BLE 状态集成（HA First + ESPHome Bluetooth Proxy）

> 状态：协议层 12 单测全过（含写命令帧）；HA 胶水层离线未实测，安装后需实机验收。

## 工作模型（事件触发 + 定时轮询）
- **开机/广播出现** → 立即查询一次（Proxy 转发广播，回调触发 `async_request_refresh`）
- **在线期间** → 每 `interval` 秒（UI 可配，默认 300s）定时查询
- **关机/广播超时**（>90s 无广播）→ coordinator 失败态，实体 unavailable，停止连接省 Proxy 资源
- **手动刷新按钮** → 立即查询
- **低电量通知** → 电量 ≤ 阈值（UI 可配，默认 20%）发一次 HA 通知

查询用 bleak 连 GATT → 订阅 notify → 发 `D0`(电量)/`CC`(ANC+环境声)/`C6`(固件)/`08`(游戏) → 解析 → 断开。
**并发安全**：耳机连着 iPhone 播放时独立连接不影响音频（真机验证）。

## 为什么不是被动广播
W820NB 广播里没有电量/ANC 数据，必须 GATT 连接 + 发命令 + 收 notify（与体重秤不同）。

## 实体
| 实体 | 类型 | 说明 |
|---|---|---|
| `sensor.w820nb_battery` | 电量 % | 真机 96% |
| `sensor.w820nb_anc_mode` | 文本 | Normal/ANC(降噪)/Ambient(通透)；真机=降噪 |
| `sensor.w820nb_ambient` | 数值 | 环境声等级，真机 6 |
| `sensor.w820nb_firmware` | 文本 | 真机 03.00.03 |
| `sensor.w820nb_game_mode` | on/off | 真机 off |
| `binary_sensor.w820nb_online` | 连接 | 广播在窗口内且查询成功 |
| `button.w820nb_refresh_now` | 按钮 | 手动刷新 |
| `select.w820nb_anc_mode_control` | 选择 | **写**：Normal/ANC/Ambient |
| `switch.w820nb_game_mode_control` | 开关 | **写**：游戏模式开关 |

## MAC 地址（注意）
默认 `CC:14:B0:BA:85:F4`（HA 2026-12-08 实扫，第三段 B0）。
早期 Mac GATT 读到的是 `CC:14:BC:BA:85:F4`（第三段 BC），广播 manufacturer 尾字节 `bcba85f4`。
两者差异待真机部署确认——config_flow 允许输入实际扫到的地址覆盖默认值。

## 安装
1. 确认 HA bluetooth 集成经 ESPHome Proxy 能看到耳机广播
2. 复制整个 `custom_components/edifier_w820nb/` 到 HA 的 `config/custom_components/`
3. 重启 HA → 设备与服务 → 添加集成 → 搜 "EDIFIER W820NB" → 填实际 MAC
4. 集成页 → 配置 → 可改轮询间隔(10-3600s)与低电量阈值
5. 开关（select/switch）为**写操作**，会改耳机易失配置，重启耳机后恢复默认

## 协议与安全边界
- 帧 `AA|len|payload|sum_hi|sum_lo`，checksum=`0x2019+sum(前字节)`；应答 `BB...`
- D0/CC/C6/08 是**请求 opcode**（AA 帧 payload[0]），BB 是应答头——已核对（docs/command-audit.md）
- 写命令：ANC `C1 01/02/03`（正常/降噪/通透）、游戏 `09 01/00`
- **只暴露**上述语义明确的写命令；破坏性命令（CD断开/CE关机/CF重配对/07恢复出厂）**未实现、严禁误发**

## 核对点（离线未实测）
1. `async_register_callback` 的 `{"address": ...}` matcher 能否收到 Proxy 广播
2. `async_ble_device_from_address(..., connectable=True)` 在此地址下能否拿到设备（MAC 差异相关）
3. HA 自带 bleak 版本与 `BleakClient` API
4. ANC mode 语义已由命令审计确认（01正常/02降噪/03通透），写后读回验证

## 证据
`devices/w820nb-ble/W820NB-BLE并发连接测试.md`（真机并发读取）、`docs/command-audit.md`（命令语义+写帧审计）。
