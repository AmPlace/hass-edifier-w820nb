#!/usr/bin/env python3
"""漫步者 W820NB BLE 控制协议（纯函数，可离线单测）。

协议来源: estevao-tarifa/edifier-macos docs/protocol.md；本机真机验证
(W820NB-BLE并发连接测试.md，iPhone 播放期间 Mac 独立 GATT 读取成功)。

帧格式(请求): AA | len | payload | sum_hi | sum_lo ; checksum = 0x2019 + sum(前面所有字节)
应答(notify): BB | len | payload | sum_hi | sum_lo (同样校验，含 0x2019 基数)
"""
from dataclasses import dataclass

SERVICE_UUID = "48097901-1a48-11e9-ab14-d663bd873d93"
WRITE_UUID = "48090002-1a48-11e9-ab14-d663bd873d93"
NOTIFY_UUID = "48090001-1a48-11e9-ab14-d663bd873d93"
CHECK_BASIS = 0x2019

# 查询命令（真机验证）
CMD_ANC_AMBIENT = "CC"   # -> BB 03 CC <mode> <ambient>
CMD_BATTERY = "D0"       # -> BB 02 D0 <percent>
CMD_FIRMWARE = "C6"      # -> BB 04 C6 <3 bytes>
CMD_GAME = "08"          # -> BB 02 08 <flag>
CMD_MAC = "C8"           # -> BB 07 C8 <6 bytes> ...
CMD_NAME = "C9"

# 写命令（L2 源码+抓包确认，docs/command-audit.md；改易失配置，可逆）
CMD_SET_ANC = "C1"       # payload C1 <mode>: 01=正常 02=降噪 03=通透
CMD_SET_GAME = "09"      # payload 09 <flag>: 01=开 00=关
ANC_NORMAL, ANC_NOISE_CANCEL, ANC_AMBIENT = 1, 2, 3


def checksum(data: bytes) -> int:
    return (CHECK_BASIS + sum(data)) & 0xFFFF


def build_request(payload_hex: str) -> bytes:
    p = bytes.fromhex(payload_hex)
    body = bytes([0xAA, len(p)]) + p
    s = checksum(body)
    return body + bytes([(s >> 8) & 0xFF, s & 0xFF])


def build_set_anc(mode: int) -> bytes:
    """设 ANC 模式：1=正常 2=降噪 3=通透。如 C1 02 -> AA02C1022188。"""
    if mode not in (ANC_NORMAL, ANC_NOISE_CANCEL, ANC_AMBIENT):
        raise ValueError(f"非法 ANC mode: {mode}")
    return build_request(f"C1{mode:02X}")


def build_set_game(on: bool) -> bytes:
    """游戏模式开关：开 09 01 -> AA02090120CF；关 09 00 -> AA02090020CE。"""
    return build_request("0901" if on else "0900")


def verify_response(data: bytes) -> bool:
    """校验 notify 帧: BB len payload csum_hi csum_lo。

    严格校验三点（缺一即拒，避免 BLE 分片/截断造成误解析）:
      1. 帧头 0xBB
      2. 长度自洽: len 字段 == 实际 payload 字节数（data[2:-2]）
      3. checksum = 0x2019 + sum(body)
    """
    if len(data) < 5 or data[0] != 0xBB:
        return False
    declared = data[1]
    actual_payload = len(data) - 4          # 去掉 BB,len,csum_hi,csum_lo
    if declared != actual_payload:
        return False                         # E2: len 不一致直接拒
    body = data[:-2]
    expected = checksum(body)
    actual = (data[-2] << 8) | data[-1]
    return expected == actual


@dataclass(frozen=True)
class Status:
    battery_pct: int = None
    anc_mode: int = None        # 1=Normal 2=ANC(降噪) 3=Ambient(通透)，见 docs/command-audit.md
    ambient: int = None
    firmware: str = None
    game_mode: bool = None


def parse_notify(data: bytes, status: Status) -> Status:
    """把一条 notify 解析合并进 status，返回新 Status。"""
    if not verify_response(data):
        return status
    payload = data[2:-2]  # 去 BB len 和 checksum
    if not payload:
        return status
    cmd = payload[0]
    if cmd == 0xD0 and len(payload) >= 2:
        return Status(battery_pct=payload[1], anc_mode=status.anc_mode,
                      ambient=status.ambient, firmware=status.firmware,
                      game_mode=status.game_mode)
    if cmd == 0xCC and len(payload) >= 3:
        return Status(battery_pct=status.battery_pct, anc_mode=payload[1],
                      ambient=payload[2], firmware=status.firmware,
                      game_mode=status.game_mode)
    if cmd == 0xC6 and len(payload) >= 4:
        fw = ".".join(str(b) for b in payload[1:4])
        return Status(battery_pct=status.battery_pct, anc_mode=status.anc_mode,
                      ambient=status.ambient, firmware=fw, game_mode=status.game_mode)
    if cmd == 0x08 and len(payload) >= 2:
        return Status(battery_pct=status.battery_pct, anc_mode=status.anc_mode,
                      ambient=status.ambient, firmware=status.firmware,
                      game_mode=(payload[1] != 0))
    return status
