"""常量。"""
DOMAIN = "edifier_w820nb"
DEFAULT_NAME = "EDIFIER W820NB"
DEFAULT_INTERVAL = 300       # 在线时轮询间隔（秒）
DEFAULT_LOW_BATTERY = 20     # 低电量通知阈值（%）
ADV_TIMEOUT_S = 90           # 广播超过此秒数未收到 → 判定关机/离线
MIN_REFRESH_GAP_S = 30       # 事件触发刷新的最小间隔，防广播风暴
NOTIFY_TIMEOUT_S = 1.5       # 单条命令等待应答超时
CONNECT_ATTEMPTS = 4         # 传给 establish_connection 的最大尝试次数
CONNECT_TIMEOUT_S = 20.0     # 单次连接超时（HA 建议 ≥10s）
MAC_ADDRESS = "CC:14:B0:BA:85:F4"  # HA 实扫地址（第三段 B0）
# 注：早期 Mac GATT 读到 CC:14:BC:BA:85:F4（BC）。config_flow 可覆盖。

CONF_INTERVAL = "interval"
CONF_LOW_BATTERY = "low_battery"


def entity_unique_id(address: str, key: str) -> str:
    """按设备 MAC 命名 unique_id，避免多台耳机实体冲突。

    同一用户添加第二台设备时若 unique_id 不带 MAC，
    后加的实体会注册失败/覆盖第一台。
    """
    mac = address.upper().replace(":", "")
    return f"w820nb_{mac}_{key}"
