"""常量。"""
DOMAIN = "edifier_w820nb"
DEFAULT_NAME = "EDIFIER W820NB"
DEFAULT_INTERVAL = 300       # 在线时轮询间隔（秒）
DEFAULT_LOW_BATTERY = 20     # 低电量通知阈值（%）
ADV_TIMEOUT_S = 90           # 广播超过此秒数未收到 → 判定关机/离线
MAC_ADDRESS = "CC:14:B0:BA:85:F4"  # HA 2026-12-08 实际扫描地址（第三段 B0）
# 注：早期 Mac 只读脚本通过 GATT 读到的是 CC:14:BC:BA:85:F4（第三段 BC），
# 广播 manufacturer 尾字节 = bcba85f4。两个地址差异原因待真机部署确认；
# 默认填 HA 实扫值，config_flow 允许用户输入实际地址覆盖。

CONF_INTERVAL = "interval"
CONF_LOW_BATTERY = "low_battery"
