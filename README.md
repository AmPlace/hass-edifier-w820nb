# EDIFIER W820NB BLE Status for Home Assistant

通过 BLE GATT 读取漫步者 W820NB（双金标版）耳机的电量、ANC 模式、环境声、固件版本、游戏模式，并支持切换降噪模式与游戏模式。兼容 **ESPHome Bluetooth Proxy** 与 HA 原生蓝牙适配器。

> 这是个人逆向项目（非漫步者官方）。协议来自真机抓包与开源交叉验证。

## 功能
- 传感器：电量 % / ANC 模式 / 环境声等级 / 固件版本 / 游戏模式 / 在线状态
- 控制：ANC 三档（正常/降噪/通透）、游戏模式开关
- 事件触发：耳机开机/广播出现立即查询；在线期间定时轮询（UI 可配，默认 300s）；关机后标记不可用、停止连接省 Proxy 资源
- 手动刷新按钮、低电量通知（阈值 UI 可配）

## 安装（HACS 自定义源）

### 1. 添加自定义源
- HACS → 右上角 ⋮ → 自定义存储库（Custom repositories）
- 仓库地址填：`https://github.com/AmPlace/hass-edifier-w820nb`
- 类别选 **Integration（集成）** → 添加

### 2. 安装
- 在 HACS 里搜 "EDIFIER W820NB" → 下载 → 重启 HA

### 3. 配置
- 设置 → 设备与服务 → 添加集成 → 搜 "EDIFIER W820NB"
- 填耳机 BLE MAC（默认 `CC:14:B0:BA:85:F4`；若连不上试 `CC:14:BC:BA:85:F4`）
- 集成页 → 配置：轮询间隔（10–3600s）、低电量阈值（%）

## 前置条件
- HA 已装 HACS；蓝牙集成可用
- ESPHome Bluetooth Proxy 或 HA 主机蓝牙适配器能看到耳机广播
- 耳机连着 iPhone 播放时也可读取（已真机验证，不影响音频）

## 实体
| 实体 | 类型 | 说明 |
|---|---|---|
| `sensor.w820nb_battery` | 电量 | % |
| `sensor.w820nb_anc_mode` | 文本 | Normal / ANC(降噪) / Ambient(通透) |
| `sensor.w820nb_ambient` | 数值 | 环境声等级 |
| `sensor.w820nb_firmware` | 文本 | 固件版本 |
| `sensor.w820nb_game_mode` | on/off | 游戏模式 |
| `binary_sensor.w820nb_online` | 连接 | 在线状态 |
| `button.w820nb_refresh_now` | 按钮 | 手动刷新 |
| `select.w820nb_anc_mode_control` | 选择 | ANC 切换 |
| `switch.w820nb_game_mode_control` | 开关 | 游戏模式 |

## 安全边界
只读 aside，写控制仅限 ANC 与游戏模式（易失配置，可逆）。
破坏性命令（断开/关机/重配对/恢复出厂）未实现。

## 协议
- 服务 `48097901-1a48-11e9-ab14-d663bd873d93`，notify `...0001`，write `...0002`
- 帧 `AA|len|payload|checksum`（checksum=`0x2019+sum`），设备应答 `BB...`
- ANC mode：01 正常 / 02 降噪 / 03 通透；写 ANC `C1 <mode>`；游戏 `09 01/00`

## 支持机型
W820NB 双金标版（固件 03.00.03 验证）。其它 W820NB 固件/版本未验证，协议大概率通用但请自测。

## 版本
0.1.0 — 初始版本。
