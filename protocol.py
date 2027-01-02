"""Divoom Ditoo Pro BLE protocol encoder and response parser.

Ported from protocol definitions verified against physical DitooPro-Light hardware
(ISSC Transparent UART service 49535343-fe7d-4ae5-8fa9-9fafd205e455).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

SVC_UUID = "49535343-fe7d-4ae5-8fa9-9fafd205e455"
WRITE_UUID = "49535343-8841-43f4-a8d4-ecbe34729bb3"
NOTIFY_UUID = "49535343-1e4d-4bd9-ba61-23c647249616"

BLE_HEADER = bytes([0xFE, 0xEF, 0xAA, 0x55])
BLE_SEQ_MIN = 0x0101
BLE_SEQ_MAX = 0x01FF
FRAME_MAGIC = 0xAA
MATRIX_SIZE = 16
PIXEL_COUNT = MATRIX_SIZE * MATRIX_SIZE
MAX_FRAME_COLORS = 255
DEFAULT_MAX_COLORS = 48
# Ditoo Pro firmware indexes OP_ANIMATION (0x8B) and OP_USER_DEFINE (0x8C) chunks by offset_id * 256.
# BLE MTU transport chunking is handled separately in ble_manager._send_locked.
MAX_ANIM_CHUNK = 256

# Opcodes
OP_SET_VOLUME = 0x08
OP_GET_VOLUME = 0x09
OP_SET_DATETIME = 0x18
OP_KEYBOARD_LIGHT = 0x23
OP_TRANSPORT_ACK = 0x33
OP_GET_FIRMWARE = 0x37
OP_SET_STILL = 0x44
OP_SET_BOX_MODE = 0x45
OP_SET_WEATHER = 0x5F
OP_TOOL = 0x72
OP_SET_BRIGHTNESS = 0x74
OP_ANIMATION = 0x8B
OP_USER_DEFINE = 0x8C

# Display modes
MODE_CLOCK = 0
MODE_LIGHT = 1
MODE_CLOUD = 2
MODE_VJ = 3
MODE_VISUALIZER = 4
MODE_CUSTOM = 5

# Keyboard actions
KB_PREV = 0
KB_NEXT = 1
KB_TOGGLE = 2

# Weather icons
WEATHER_CLEAR = 1
WEATHER_FEW_CLOUDS = 2
WEATHER_SCATTERED = 3
WEATHER_BROKEN = 4
WEATHER_SHOWER = 5
WEATHER_RAIN = 6
WEATHER_THUNDER = 7
WEATHER_SNOW = 8
WEATHER_MIST = 9

RgbColor = tuple[int, int, int]


@dataclass(frozen=True)
class DeviceResponse:
    original_command: int
    ack: bool
    ack_byte: int
    data: bytes


def checksum16(data: bytes) -> int:
    return sum(data) & 0xFFFF


def next_seq(current: int) -> int:
    if not (BLE_SEQ_MIN <= current <= BLE_SEQ_MAX):
        return BLE_SEQ_MIN
    return BLE_SEQ_MIN if current == BLE_SEQ_MAX else current + 1


def encode_ble_envelope(opcode: int, payload: bytes, sequence: int) -> bytes:
    """Wrap opcode + payload in Ditoo Pro BLE envelope (fe ef aa 55 ...)."""
    if not (0 <= opcode <= 0xFF):
        raise ValueError(f"opcode out of range: {opcode}")
    inner = bytes([opcode]) + payload
    if len(inner) > 0xFFFF - 7:
        raise ValueError(f"payload too large: {len(inner)}")
    body = (
        struct.pack("<H", len(inner) + 7)
        + struct.pack(">H", sequence)
        + b"\x00\x00\x00"
        + inner
    )
    return BLE_HEADER + body + struct.pack("<H", checksum16(body))


def chunk_bytes(data: bytes, chunk_size: int = 20) -> list[bytes]:
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]


MAX_RESPONSE_FRAME = 1024


def _try_parse_response_at(buffer: bytes, offset: int) -> tuple[DeviceResponse, int] | None:
    total = len(buffer)
    if total - offset < 9 or buffer[offset] != 0x01:
        return None
    field_len = struct.unpack_from("<H", buffer, offset + 1)[0]
    size = field_len + 4
    if size < 9 or size > MAX_RESPONSE_FRAME or total - offset < size:
        return None
    frame = buffer[offset : offset + size]
    if frame[3] != 0x04 or frame[-1] != 0x02:
        return None
    expected = checksum16(frame[1:-3])
    actual = struct.unpack_from("<H", frame, size - 3)[0]
    if expected != actual:
        return None
    ack_byte = frame[5]
    return (
        DeviceResponse(
            original_command=frame[4],
            ack=(ack_byte == 0x55),
            ack_byte=ack_byte,
            data=bytes(frame[6:-3]),
        ),
        offset + size,
    )


def parse_response_stream(buffer: bytes) -> tuple[list[DeviceResponse], bytes]:
    """Parse complete 0x01..0x02 response frames, returning (responses, remainder)."""
    responses: list[DeviceResponse] = []
    offset = 0
    total = len(buffer)
    while total - offset >= 3:
        if buffer[offset] != 0x01:
            offset += 1
            continue
        field_len = struct.unpack_from("<H", buffer, offset + 1)[0]
        size = field_len + 4
        if size < 9 or size > MAX_RESPONSE_FRAME:
            offset += 1
            continue
        if total - offset >= 4 and buffer[offset + 3] != 0x04:
            offset += 1
            continue
        if total - offset < size:
            break
        parsed = _try_parse_response_at(buffer, offset)
        if parsed is not None:
            resp, next_off = parsed
            responses.append(resp)
            offset = next_off
            continue
        offset += 1
    return responses, bytes(buffer[offset:])


def bits_per_pixel(color_count: int) -> int:
    if not (1 <= color_count <= 256):
        raise ValueError(f"color_count out of range: {color_count}")
    bpp = 0
    cap = 1
    while cap < color_count:
        bpp += 1
        cap <<= 1
    return bpp


def _limit_palette(rgb: bytearray, palette: list[RgbColor], max_colors: int = MAX_FRAME_COLORS) -> list[RgbColor]:
    """Merge closest RGB pairs until palette <= max_colors."""
    while len(palette) > max_colors:
        keep, drop = 0, 1
        best_dist = 1 << 30
        n = len(palette)
        for i in range(n):
            a0, a1, a2 = palette[i]
            for j in range(i + 1, n):
                b0, b1, b2 = palette[j]
                d = (a0 - b0) ** 2 + (a1 - b1) ** 2 + (a2 - b2) ** 2
                if d < best_dist:
                    keep, drop, best_dist = i, j, d
                    if d == 0:
                        break
            if best_dist == 0:
                break
        src = palette[drop]
        dst = palette[keep]
        for p in range(0, len(rgb), 3):
            if rgb[p] == src[0] and rgb[p + 1] == src[1] and rgb[p + 2] == src[2]:
                rgb[p], rgb[p + 1], rgb[p + 2] = dst
        palette.pop(drop)
    return palette


def _quantize_rgb_strip(rgb_bytes: bytes, width: int, height: int, max_colors: int) -> bytes | None:
    """Quantize an RGB buffer with PIL MedianCut (no dithering). Returns None if PIL unavailable."""
    try:
        from PIL import Image
    except ImportError:
        return None
    img = Image.frombytes("RGB", (width, height), rgb_bytes)
    quantized = img.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    return quantized.convert("RGB").tobytes()


def encode_frame_rgb(rgb_bytes: bytes, time_ms: int = 150, max_colors: int = DEFAULT_MAX_COLORS) -> bytes:
    """Encode 16x16 RGB (768 bytes) into a Divoom 0xAA animation frame."""
    if len(rgb_bytes) != PIXEL_COUNT * 3:
        raise ValueError(f"Expected {PIXEL_COUNT * 3} RGB bytes, got {len(rgb_bytes)}")
    time_ms = max(0, min(0xFFFF, int(time_ms)))
    limit = max(2, min(MAX_FRAME_COLORS, int(max_colors)))
    rgb = bytearray(rgb_bytes)
    seen: dict[RgbColor, int] = {}
    palette: list[RgbColor] = []
    for i in range(PIXEL_COUNT):
        base = i * 3
        c = (rgb[base], rgb[base + 1], rgb[base + 2])
        if c not in seen:
            seen[c] = len(palette)
            palette.append(c)

    if len(palette) > limit:
        q_bytes = _quantize_rgb_strip(bytes(rgb), MATRIX_SIZE, MATRIX_SIZE, limit)
        if q_bytes is not None:
            rgb = bytearray(q_bytes)
            seen = {}
            palette = []
            for i in range(PIXEL_COUNT):
                base = i * 3
                c = (rgb[base], rgb[base + 1], rgb[base + 2])
                if c not in seen:
                    seen[c] = len(palette)
                    palette.append(c)
        if len(palette) > limit:
            palette = _limit_palette(rgb, palette, limit)
            seen = {c: idx for idx, c in enumerate(palette)}

    if len(palette) == 1:
        extra = (255, 255, 255) if palette[0] == (0, 0, 0) else (0, 0, 0)
        palette.append(extra)

    bpp = bits_per_pixel(len(palette))
    byte_count = (PIXEL_COUNT * bpp + 7) // 8
    pix_out = bytearray(byte_count)
    bit_buf = 0
    bit_cnt = 0
    out_off = 0
    for i in range(PIXEL_COUNT):
        base = i * 3
        idx = seen[(rgb[base], rgb[base + 1], rgb[base + 2])]
        bit_buf |= idx << bit_cnt
        bit_cnt += bpp
        while bit_cnt >= 8:
            pix_out[out_off] = bit_buf & 0xFF
            out_off += 1
            bit_buf >>= 8
            bit_cnt -= 8
    if bit_cnt > 0:
        pix_out[out_off] = bit_buf & 0xFF

    pal_bytes = bytearray()
    for r, g, b in palette:
        pal_bytes.extend((r, g, b))

    length = 7 + len(pal_bytes) + len(pix_out)
    header = struct.pack("<BHHBB", FRAME_MAGIC, length, time_ms, 0, len(palette))
    return header + bytes(pal_bytes) + bytes(pix_out)


def encode_animation_frames(
    frames: Sequence[tuple[bytes, int]],
    max_colors: int = DEFAULT_MAX_COLORS,
) -> bytes:
    """Encode list of (rgb_768_bytes, time_ms) into concatenated Divoom frames with shared palette."""
    if not frames:
        raise ValueError("frames must not be empty")
    if len(frames) == 1:
        return encode_frame_rgb(frames[0][0], frames[0][1], max_colors=max_colors)
    limit = max(2, min(MAX_FRAME_COLORS, int(max_colors)))
    unique_colors: set[RgbColor] = set()
    exceeds = False
    for rgb, _ in frames:
        if len(rgb) != PIXEL_COUNT * 3:
            raise ValueError(f"Expected {PIXEL_COUNT * 3} RGB bytes, got {len(rgb)}")
        if not exceeds:
            for i in range(0, len(rgb), 3):
                unique_colors.add((rgb[i], rgb[i + 1], rgb[i + 2]))
                if len(unique_colors) > limit:
                    exceeds = True
                    break

    if exceeds:
        n = len(frames)
        width = MATRIX_SIZE * n
        strip = bytearray(width * MATRIX_SIZE * 3)
        row_stride = width * 3
        frame_row = MATRIX_SIZE * 3
        for idx, (rgb, _) in enumerate(frames):
            x_off = idx * frame_row
            for y in range(MATRIX_SIZE):
                src = y * frame_row
                dst = y * row_stride + x_off
                strip[dst : dst + frame_row] = rgb[src : src + frame_row]
        q_strip = _quantize_rgb_strip(bytes(strip), width, MATRIX_SIZE, limit)
        if q_strip is not None:
            remapped: list[tuple[bytes, int]] = []
            for idx, (_, t) in enumerate(frames):
                x_off = idx * frame_row
                fr = bytearray(PIXEL_COUNT * 3)
                for y in range(MATRIX_SIZE):
                    src = y * row_stride + x_off
                    dst = y * frame_row
                    fr[dst : dst + frame_row] = q_strip[src : src + frame_row]
                remapped.append((bytes(fr), t))
            return b"".join(encode_frame_rgb(rgb, t, max_colors=limit) for rgb, t in remapped)

    return b"".join(encode_frame_rgb(rgb, t, max_colors=limit) for rgb, t in frames)


def build_still_command(rgb_bytes: bytes) -> tuple[int, bytes]:
    frame = encode_frame_rgb(rgb_bytes, 1000)
    return OP_SET_STILL, b"\x00\x0a\x0a\x04" + frame


def build_animation_commands(anim_bytes: bytes) -> list[tuple[int, bytes]]:
    if not anim_bytes:
        raise ValueError("anim_bytes must not be empty")
    total = len(anim_bytes)
    cmds: list[tuple[int, bytes]] = [(OP_ANIMATION, struct.pack("<BI", 0, total))]
    for offset_id, offset in enumerate(range(0, total, MAX_ANIM_CHUNK)):
        part = anim_bytes[offset : offset + MAX_ANIM_CHUNK]
        cmds.append((OP_ANIMATION, struct.pack("<BIH", 1, total, offset_id) + part))
    return cmds


def build_brightness(brightness: int) -> tuple[int, bytes]:
    return OP_SET_BRIGHTNESS, bytes([max(0, min(100, int(brightness)))])


def build_volume(volume: int) -> tuple[int, bytes]:
    return OP_SET_VOLUME, bytes([max(0, min(15, int(volume)))])


def build_keyboard_light(action: int = KB_NEXT) -> tuple[int, bytes]:
    if action not in (KB_PREV, KB_NEXT, KB_TOGGLE):
        raise ValueError(f"Invalid keyboard light action: {action}")
    return OP_KEYBOARD_LIGHT, bytes([action])


def build_datetime(dt: datetime | None = None) -> tuple[int, bytes]:
    dt = dt or datetime.now()
    return OP_SET_DATETIME, bytes([dt.year % 100, dt.year // 100, dt.month, dt.day, dt.hour, dt.minute, dt.second])


def build_clock(
    style: int = 0,
    color: RgbColor = (255, 255, 255),
    hour24: bool = True,
    weather: bool = False,
    temperature: bool = False,
    date: bool = False,
) -> tuple[int, bytes]:
    style = max(0, min(18, int(style)))
    r, g, b = (max(0, min(255, int(c))) for c in color)
    return OP_SET_BOX_MODE, bytes(
        [MODE_CLOCK, 1 if hour24 else 0, style, 1, int(weather), int(temperature), int(date), r, g, b]
    )


def build_light(color: RgbColor, brightness: int = 70, effect: int = 0) -> tuple[int, bytes]:
    r, g, b = (max(0, min(255, int(c))) for c in color)
    return OP_SET_BOX_MODE, bytes([MODE_LIGHT, r, g, b, max(0, min(100, int(brightness))), max(0, min(5, int(effect))), 1, 0, 0, 0])


def build_screen_off(brightness: int = 0) -> tuple[int, bytes]:  # noqa: ARG001
    # Ditoo Pro FW 306001 treats MODE_LIGHT (0x45 0x01) with effect=0 as white lamp mode;
    # set hardware brightness to 0 (paired with an all-black frame in server.apply_screen_off).
    return build_brightness(0)


def build_visualizer(index: int = 0) -> tuple[int, bytes]:
    return OP_SET_BOX_MODE, bytes([MODE_VISUALIZER, max(0, min(11, int(index))), 0, 0, 0, 0, 0, 0, 0, 0])


def build_weather(celsius: float, icon: int = WEATHER_CLEAR) -> tuple[int, bytes]:
    temp = max(-128, min(127, int(round(celsius))))
    icon = max(WEATHER_CLEAR, min(WEATHER_MIST, int(icon)))
    return OP_SET_WEATHER, bytes([temp & 0xFF, icon])


def build_countdown(minutes: int, seconds: int, on: bool = True) -> tuple[int, bytes]:
    m = max(0, min(59, int(minutes)))
    s = max(0, min(59, int(seconds)))
    return OP_TOOL, bytes([3, 1 if on else 0, m, s])


def build_slot_commands(slot: int, anim_bytes: bytes) -> list[tuple[int, bytes]]:
    slot = max(0, min(2, int(slot)))
    total = len(anim_bytes)
    cmds: list[tuple[int, bytes]] = [(OP_USER_DEFINE, bytes([0]) + struct.pack("<IB", total, slot))]
    for idx, off in enumerate(range(0, total, MAX_ANIM_CHUNK)):
        part = anim_bytes[off : off + MAX_ANIM_CHUNK]
        cmds.append((OP_USER_DEFINE, struct.pack("<BIH", 1, total, idx) + part))
    cmds.append((OP_USER_DEFINE, bytes([2])))
    return cmds


def wmo_to_divoom_icon(code: int) -> int:
    if code == 0:
        return WEATHER_CLEAR
    if code in (1,):
        return WEATHER_FEW_CLOUDS
    if code in (2,):
        return WEATHER_SCATTERED
    if code in (3,):
        return WEATHER_BROKEN
    if code in (45, 48):
        return WEATHER_MIST
    if code in (51, 53, 55, 56, 57, 80, 81, 82):
        return WEATHER_SHOWER
    if code in (61, 63, 65, 66, 67):
        return WEATHER_RAIN
    if code in (71, 73, 75, 77, 85, 86):
        return WEATHER_SNOW
    if code in (95, 96, 99):
        return WEATHER_THUNDER
    return WEATHER_FEW_CLOUDS


OP_SLEEP = 0x40
OP_GAME = 0xA0
OP_EXTENDED = 0xBD
EXT_SHOW_SLOT = 0x17

DITOO_GAMES = [
    "Pixel Slot", "Pixel Dice", "Magic 8 Box", "Astro Battle", "Flappy Wings",
    "Pixel Snake", "Pixel Race", "Block Eliminator", "PixelFrog", "Gomoku",
    "Pixel Match", "Pixel Crush", "Pixel Fighter", "Pixel Bee", "Pixel Battle",
]


def build_show_slot(slot: int) -> list[tuple[int, bytes]]:
    s = max(0, min(2, int(slot)))
    return [(OP_SET_BOX_MODE, bytes([MODE_CUSTOM])), (OP_EXTENDED, bytes([EXT_SHOW_SLOT, s]))]


def build_cloud_channel() -> tuple[int, bytes]:
    return OP_SET_BOX_MODE, bytes([MODE_CLOUD])


def build_custom_channel() -> tuple[int, bytes]:
    return OP_SET_BOX_MODE, bytes([MODE_CUSTOM])


def build_vj(index: int = 0) -> tuple[int, bytes]:
    return OP_SET_BOX_MODE, bytes([MODE_VJ, max(0, min(15, int(index)))])


def build_game(game_id: int) -> tuple[int, bytes]:
    gid = max(0, min(len(DITOO_GAMES), int(game_id)))
    if gid == 0:
        return OP_GAME, bytes([0, 0])
    return OP_GAME, bytes([1, gid])


def build_sleep(
    minutes: int = 30,
    sound_mode: int = 0,
    volume: int = 40,
    color: RgbColor = (255, 140, 60),
    brightness: int = 35,
    on: bool = True,
) -> tuple[int, bytes]:
    m = max(1, min(255, int(minutes)))
    mode = max(0, min(255, int(sound_mode)))
    vol = max(0, min(100, int(volume)))
    br = max(0, min(100, int(brightness)))
    r, g, b = (max(0, min(255, int(c))) for c in color)
    return OP_SLEEP, bytes([m, mode, 1 if on else 0, 0, 0, vol, r, g, b, br])
