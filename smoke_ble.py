"""Quick live BLE probe for Divoom Ditoo Pro."""
import asyncio
import struct
from bleak import BleakClient, BleakScanner

SVC_UUID = "49535343-fe7d-4ae5-8fa9-9fafd205e455"
WRITE_UUID = "49535343-8841-43f4-a8d4-ecbe34729bb3"
NOTIFY_UUID = "49535343-1e4d-4bd9-ba61-23c647249616"
BLE_HEADER = bytes([0xFE, 0xEF, 0xAA, 0x55])


def checksum16(data: bytes) -> int:
    return sum(data) & 0xFFFF


def encode_ble(opcode: int, payload: bytes, seq: int) -> bytes:
    inner = bytes([opcode]) + payload
    body = struct.pack("<H", len(inner) + 7) + struct.pack(">H", seq) + b"\x00\x00\x00" + inner
    return BLE_HEADER + body + struct.pack("<H", checksum16(body))


def parse_responses(buf: bytes):
    out = []
    off = 0
    while len(buf) - off >= 3:
        if buf[off] != 0x01:
            off += 1
            continue
        size = struct.unpack_from("<H", buf, off + 1)[0] + 4
        if len(buf) - off < size:
            break
        frame = buf[off : off + size]
        if size >= 9 and frame[-1] == 0x02 and frame[3] == 0x04:
            exp = checksum16(frame[1:-3])
            act = struct.unpack_from("<H", frame, size - 3)[0]
            if exp == act:
                out.append((frame[4], frame[5], frame[6:-3]))
        off += size
    return out, buf[off:]


def make_solid_frame(r: int, g: int, b: int, time_ms: int = 200) -> bytes:
    pal = bytes([r, g, b, 0, 0, 0])
    pix = bytes(32)  # 256 pixels * 1 bpp = 32 bytes (all index 0)
    length = 7 + len(pal) + len(pix)
    return struct.pack("<BHHBB", 0xAA, length, time_ms, 0, 2) + pal + pix


def make_checker_frame(c1, c2, time_ms: int = 200) -> bytes:
    pal = bytes([*c1, *c2])
    out = bytearray(32)
    for i in range(256):
        x, y = i & 15, i >> 4
        idx = ((x // 2) + (y // 2)) & 1
        out[i >> 3] |= idx << (i & 7)
    length = 7 + len(pal) + len(out)
    return struct.pack("<BHHBB", 0xAA, length, time_ms, 0, 2) + pal + bytes(out)


async def main() -> None:
    print("Scanning BLE for 8s...")
    discovered = await BleakScanner.discover(timeout=8.0, return_adv=True)
    target = None
    for addr, (dev, adv) in discovered.items():
        name = dev.name or adv.local_name or ""
        uuids = [u.lower() for u in (adv.service_uuids or [])]
        if "ditoo" in name.lower() or SVC_UUID in uuids:
            print(f"FOUND: {name!r} addr={addr} rssi={adv.rssi} uuids={uuids}")
            if "light" in name.lower() or SVC_UUID in uuids:
                target = dev
    if not target:
        print(f"DitooPro-Light NOT found. Total BLE devices seen: {len(discovered)}")
        for addr, (dev, adv) in list(discovered.items())[:25]:
            name = dev.name or adv.local_name or ""
            if name:
                print(f"  - {name!r} ({addr}) rssi={adv.rssi} uuids={adv.service_uuids}")
        return

    print(f"Connecting to {target.name!r} ({target.address})...")
    async with BleakClient(target, timeout=15.0) as client:
        print(f"Connected! mtu_size={getattr(client, 'mtu_size', None)}")
        w_char = client.services.get_characteristic(WRITE_UUID)
        n_char = client.services.get_characteristic(NOTIFY_UUID)
        print(f"WRITE props={w_char.properties} max_wwr={w_char.max_write_without_response_size}")
        print(f"NOTIFY props={n_char.properties}")

        rx_buf = bytearray()
        ack_ev = asyncio.Event()
        expected_seq = [0]

        def on_notify(_sender, data: bytearray):
            nonlocal rx_buf
            rx_buf.extend(data)
            resps, rem = parse_responses(bytes(rx_buf))
            rx_buf = bytearray(rem)
            for orig, ack, payload in resps:
                print(f"  <- reply orig=0x{orig:02x} ack=0x{ack:02x} data={payload.hex()}")
                if orig == 0x33 and len(payload) == 4 and payload[0] == (expected_seq[0] & 0xFF):
                    ack_ev.set()

        await client.start_notify(NOTIFY_UUID, on_notify)
        seq = 0x0101

        async def send_cmd(opcode: int, payload: bytes, chunk_size: int = 20, wwr: bool = True):
            nonlocal seq
            cur = seq
            seq = 0x0101 if seq == 0x01FF else seq + 1
            expected_seq[0] = cur
            ack_ev.clear()
            wire = encode_ble(opcode, payload, cur)
            for off in range(0, len(wire), chunk_size):
                await client.write_gatt_char(WRITE_UUID, wire[off : off + chunk_size], response=not wwr)
            try:
                await asyncio.wait_for(ack_ev.wait(), timeout=3.0)
                return True
            except TimeoutError:
                print(f"  !! timeout waiting ACK for op=0x{opcode:02x} seq=0x{cur:04x}")
                return False

        # Test primer with writeWithoutResponse first
        print("Primer (GetVolume) wwr=True...")
        ok = await send_cmd(0x09, b"", wwr=True)
        use_wwr = ok
        if not ok:
            print("Retrying primer wwr=False...")
            ok = await send_cmd(0x09, b"", wwr=False)
            use_wwr = False
        print(f"Primer ok={ok} use_wwr={use_wwr}")
        await asyncio.sleep(0.2)

        print("GetFirmware...")
        await send_cmd(0x37, b"\x00", wwr=use_wwr)
        await asyncio.sleep(0.15)

        print("SetBrightness 70...")
        await send_cmd(0x74, bytes([70]), wwr=use_wwr)
        await asyncio.sleep(0.1)

        print("Sending pink/mint still frame (opcode 0x44)...")
        still = make_checker_frame((255, 105, 180), (90, 240, 200))
        await send_cmd(0x44, b"\x00\x0a\x0a\x04" + still, chunk_size=20, wwr=use_wwr)
        await asyncio.sleep(1.5)

        print("Sending 4-frame heart-pulse animation (opcode 0x8b)...")
        frames = (
            make_solid_frame(255, 60, 120, 250)
            + make_solid_frame(255, 130, 180, 250)
            + make_solid_frame(120, 220, 255, 250)
            + make_solid_frame(180, 100, 255, 250)
        )
        await send_cmd(0x8B, struct.pack("<BI", 0, len(frames)), chunk_size=20, wwr=use_wwr)
        for idx, off in enumerate(range(0, len(frames), 256)):
            part = frames[off : off + 256]
            await send_cmd(0x8B, struct.pack("<BIH", 1, len(frames), idx) + part, chunk_size=20, wwr=use_wwr)
            await asyncio.sleep(0.04)

        print("DONE! Keeping frame visible.")
        await asyncio.sleep(0.5)
        await client.stop_notify(NOTIFY_UUID)


if __name__ == "__main__":
    asyncio.run(main())
