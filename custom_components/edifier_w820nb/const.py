"""常量。"""
DOMAIN = "edifier_w820nb"
DEFAULT_NAME = "EDIFIER W820NB"
DEFAULT_INTERVAL = 300       # 在线时轮询间隔（秒）
DEFAULT_LOW_BATTERY = 20     # 低电量通知阈值（%）
ADV_TIMEOUT_S = 90           # 广播超过此秒数未收到 → 判定关机/离线
MIN_REFRESH_GAP_S = 30       # 事件触发刷新的最小间隔，防广播风暴
NOTIFY_TIMEOUT_S = 1.5       # 单条命令等待应答超时
CONNECT_RETRIES = 3          # GATT 连接重试次数（应对 ESP32-C6 间歇失败）
RETRY_BACKOFF_S = 1.0        # 重试退避基数（秒，线性递增）
MAC_ADDRESS = "CC:14:B0:BA:85:F4"  # HA 实扫地址（第三段 B0）
# 注：早期 Mac GATT 读到 CC:14:BC:BA:85:F4（BC）。config_flow 可覆盖。

CONF_INTERVAL = "interval"
CONF_LOW_BATTERY = "low_battery"
