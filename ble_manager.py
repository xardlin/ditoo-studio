"""Single-owner serialized BLE supervisor for Divoom Ditoo Pro."""
from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

import protocol

log = logging.getLogger("ditoo.ble")

ADV_UUID_HINT = "0000ab00-0000-1000-8000-00805f9b34fb"


@dataclass
class BleStatus:
    state: str = "disconnected"  # disconnected | scanning | connecting | connected | error
    message: str = "Колонка не подключена"
    device_name: str = ""
    device_address: str = ""
    firmware: str = ""
    last_error: str = ""
    reconnect_attempts: int = 0
    mtu_size: int = 0
    chunk_size: int = 20
    last_seen: str = ""
    extra: dict = field(default_factory=dict)


class DitooBleManager:
    """Owns the BleakClient lifecycle, auto-reconnect, and serialized command queue."""

    def __init__(self, preferred_address: str = "", on_connected: Callable[[], None] | None = None) -> None:
        self.preferred_address = preferred_address
        self.on_connected = on_connected
        self.status = BleStatus()

        self._client: BleakClient | None = None
        self._seq = protocol.BLE_SEQ_MIN
        self._use_wwr = True
        self._can_write_resp = False
        self._chunk_size = 20
        self._rx_buf = bytearray()
        self._ack_event = asyncio.Event()
        self._ack_ok = False
        self._active_seq = 0
        self._reply_waiters: list[tuple[int, asyncio.Future[bytes]]] = []

        self._write_lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._wake_event = asyncio.Event()
        self._disconnect_event = asyncio.Event()
        self._supervisor_task: asyncio.Task | None = None
        self._reconnect_gen = 0
        self._upload_gen = 0
        self._last_anim_ok = True
        self._last_anim_superseded: bool = False

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected and self.status.state == "connected"

    def start(self) -> None:
        if self._supervisor_task is None or self._supervisor_task.done():
            self._stop_event.clear()
            self._supervisor_task = asyncio.create_task(self._supervise())

    async def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        self._disconnect_event.set()
        if self._supervisor_task:
            self._supervisor_task.cancel()
            try:
                await self._supervisor_task
            except (asyncio.CancelledError, Exception):
                pass
        await self._close_client()
        self.status.state = "disconnected"
        self.status.message = "Остановлено"

    async def trigger_reconnect(self) -> None:
        self._reconnect_gen += 1
        self.status.reconnect_attempts = 0
        self._wake_event.set()
        self._disconnect_event.set()
        await self._close_client()

    async def _discover(self):
        self.status.state = "scanning"
        self.status.message = "Поиск DitooPro-Light…"
        discovered = await BleakScanner.discover(timeout=6.0, return_adv=True)
        candidates = []
        for addr, (dev, adv) in discovered.items():
            name = dev.name or adv.local_name or ""
            uuids = {u.lower() for u in (adv.service_uuids or [])}
            is_ditoo = "ditoo" in name.lower() or protocol.SVC_UUID in uuids or ADV_UUID_HINT in uuids
            if not is_ditoo:
                continue
            if "audio" in name.lower() and "light" not in name.lower():
                continue
            score = 0
            if self.preferred_address and addr.upper() == self.preferred_address.upper():
                score += 100
            if "light" in name.lower():
                score += 50
            score += max(-100, adv.rssi or -80) // 10
            candidates.append((score, dev, name, adv.rssi))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _on_disconnected(self, _client: BleakClient) -> None:
        log.warning("DitooPro-Light disconnected")
        if self.status.state == "connected":
            self.status.state = "disconnected"
            self.status.message = "Связь потеряна, переподключение…"
        self._disconnect_event.set()

    def _on_notify(self, _sender, data: bytearray) -> None:
        self._rx_buf.extend(data)
        if len(self._rx_buf) > 4096:
            del self._rx_buf[:-4096]
        resps, rem = protocol.parse_response_stream(bytes(self._rx_buf))
        self._rx_buf = bytearray(rem)
        for resp in resps:
            if resp.original_command == protocol.OP_TRANSPORT_ACK:
                if (
                    len(resp.data) == 4
                    and resp.data[0] == (self._active_seq & 0xFF)
                    and resp.data[1:] == b"\x00\x00\x00"
                ):
                    self._ack_ok = resp.ack
                    self._ack_event.set()
                continue
            for i, (op, fut) in enumerate(self._reply_waiters):
                if op == resp.original_command and not fut.done():
                    self._reply_waiters.pop(i)
                    fut.set_result(resp.data)
                    break

    async def _close_client(self) -> None:
        client, self._client = self._client, None
        self._rx_buf.clear()
        for _, fut in self._reply_waiters:
            if not fut.done():
                fut.cancel()
        self._reply_waiters.clear()
        if self.status.state == "connected":
            self.status.state = "disconnected"
            self.status.message = "Связь потеряна, переподключение…"
        if client is not None:
            try:
                await client.stop_notify(protocol.NOTIFY_UUID)
            except Exception:
                pass
            try:
                await client.disconnect()
            except Exception:
                pass


    async def _send_locked(self, opcode: int, payload: bytes, timeout: float = 4.0) -> bool:
        client = self._client
        if client is None or not client.is_connected:
            raise BleakError("Not connected")
        seq = self._seq
        self._seq = protocol.next_seq(seq)
        self._active_seq = seq
        self._ack_ok = False
        self._ack_event.clear()
        wire = protocol.encode_ble_envelope(opcode, payload, seq)
        chunks = protocol.chunk_bytes(wire, self._chunk_size)
        for idx, chunk in enumerate(chunks):
            await client.write_gatt_char(protocol.WRITE_UUID, chunk, response=not self._use_wwr)
            if idx < len(chunks) - 1:
                await asyncio.sleep(0.015)
        try:
            await asyncio.wait_for(self._ack_event.wait(), timeout=timeout)
            if not self._ack_ok:
                log.warning("NACK op=0x%02x seq=0x%04x", opcode, seq)
            return self._ack_ok
        except TimeoutError:
            log.warning("ACK timeout op=0x%02x seq=0x%04x", opcode, seq)
            return False

    def _apply_write_mode(self, use_wwr: bool, max_wwr: int | None = None) -> None:
        self._use_wwr = bool(use_wwr)
        if self._use_wwr:
            eff_max = int(max_wwr if max_wwr is not None else self._chunk_size)
            self._chunk_size = min(max(20, eff_max), 480)
        else:
            self._chunk_size = 20
        self.status.chunk_size = self._chunk_size

    async def _prime(self, client: BleakClient) -> bool:
        w_char = client.services.get_characteristic(protocol.WRITE_UUID)
        if w_char is None:
            raise BleakError("Characteristic 49535343-8841 not found")
        props = set(w_char.properties or [])
        self._can_write_resp = "write" in props
        can_wwr = "write-without-response" in props
        max_wwr = int(getattr(w_char, "max_write_without_response_size", 20) or 20)
        self.status.mtu_size = int(getattr(client, "mtu_size", 0) or 0)

        modes: list[bool] = []
        if can_wwr:
            modes.append(True)
        if self._can_write_resp or not modes:
            modes.append(False)

        for try_wwr in modes:
            # Keep 277-byte 0x8B/0x8C envelopes atomic when MTU allows (verified 3/3 on FW 306001, mtu=527).
            self._apply_write_mode(try_wwr, max_wwr)
            try:
                ok = await self._send_locked(protocol.OP_GET_VOLUME, b"", timeout=3.0)
                if ok:
                    await asyncio.sleep(0.15)
                    return True
            except Exception as exc:
                log.warning("Primer attempt (wwr=%s) failed: %s", try_wwr, exc)
        return False

    async def _supervise(self) -> None:
        backoff = 2.0
        while not self._stop_event.is_set():
            gen = self._reconnect_gen
            self._wake_event.clear()
            try:
                dev = await self._discover()
                if dev is None:
                    self.status.state = "disconnected"
                    self.status.message = "DitooPro-Light не найдена. Проверьте питание колонки."
                    self.status.reconnect_attempts += 1
                    if self._reconnect_gen != gen:
                        self._wake_event.clear()
                        backoff = 2.0
                        continue
                    await self._wait_stop(min(backoff + random.uniform(0, 0.7), 15.0))
                    backoff = min(backoff * 1.5, 15.0)
                    continue

                self.status.state = "connecting"
                self.status.message = f"Подключение к {dev.name or dev.address}…"
                self.status.device_name = dev.name or "DitooPro-Light"
                self.status.device_address = dev.address
                self._disconnect_event.clear()

                client = BleakClient(dev, disconnected_callback=self._on_disconnected, timeout=15.0)
                await client.connect()
                self._client = client
                self._seq = protocol.BLE_SEQ_MIN
                self._rx_buf.clear()
                await client.start_notify(protocol.NOTIFY_UUID, self._on_notify)

                async with self._write_lock:
                    primed = await self._prime(client)
                    if not primed:
                        raise BleakError("Не получен ACK от колонки (возможно, её держит приложение на телефоне)")
                    fw = await self._query_firmware_locked()
                    if fw:
                        self.status.firmware = fw
                    log.info(
                        "BLE connected: mtu_size=%d chunk_size=%d use_wwr=%s fw=%s",
                        self.status.mtu_size,
                        self._chunk_size,
                        self._use_wwr,
                        self.status.firmware or "unknown",
                    )
                    await self._send_locked(*protocol.build_datetime())

                if self._reconnect_gen != gen or not client.is_connected or self._disconnect_event.is_set():
                    continue

                self.status.state = "connected"
                self.status.message = "Подключено к DitooPro-Light"
                self.status.last_error = ""
                self.status.reconnect_attempts = 0
                self.status.last_seen = datetime.now().strftime("%H:%M:%S")
                backoff = 2.0
                if self.on_connected:
                    self.on_connected()

                if self._reconnect_gen != gen:
                    continue
                await self._disconnect_event.wait()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                msg = str(exc) or exc.__class__.__name__
                log.warning("BLE supervisor error: %s", msg)
                self.status.state = "error"
                self.status.last_error = msg
                self.status.message = f"Ошибка BT: {msg}"
                self.status.reconnect_attempts += 1
            finally:
                await self._close_client()
            if not self._stop_event.is_set():
                if self._reconnect_gen != gen:
                    self._wake_event.clear()
                    backoff = 2.0
                    continue
                await self._wait_stop(min(backoff + random.uniform(0, 1.0), 20.0))
                backoff = min(backoff * 1.5, 20.0)

    async def _wait_stop(self, seconds: float) -> None:
        if self._stop_event.is_set():
            return
        if self._wake_event.is_set():
            self._wake_event.clear()
            return
        stop_task = asyncio.create_task(self._stop_event.wait())
        wake_task = asyncio.create_task(self._wake_event.wait())
        try:
            done, pending = await asyncio.wait(
                (stop_task, wake_task),
                timeout=seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            if wake_task in done:
                self._wake_event.clear()
        except asyncio.CancelledError:
            for task in (stop_task, wake_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(stop_task, wake_task, return_exceptions=True)
            raise

    async def _query_firmware_locked(self) -> str:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[bytes] = loop.create_future()
        waiter = (protocol.OP_GET_FIRMWARE, fut)
        self._reply_waiters.append(waiter)
        try:
            await self._send_locked(protocol.OP_GET_FIRMWARE, b"\x00", timeout=2.5)
            data = await asyncio.wait_for(fut, timeout=2.0)
            if len(data) >= 5 and data[0] >= 1:
                ver = int.from_bytes(data[1:5], "little")
                return str(ver)
        except TimeoutError:
            pass
        finally:
            try:
                self._reply_waiters.remove(waiter)
            except ValueError:
                pass
        return ""

    async def send_command(self, opcode: int, payload: bytes) -> bool:
        if not self.connected:
            return False
        async with self._write_lock:
            if not self.connected:
                return False
            return await self._send_locked(opcode, payload)

    async def send_still(self, rgb_bytes: bytes) -> bool:
        op, payload = protocol.build_still_command(rgb_bytes)
        return await self.send_command(op, payload)

    async def _abort_animation_locked(self) -> None:
        if not self.connected:
            return
        try:
            await self._send_locked(protocol.OP_ANIMATION, bytes([2]), timeout=1.0)
        except Exception:
            pass

    async def send_animation(self, anim_bytes: bytes, inter_packet_delay: float = 0.05) -> bool:
        if not self.connected:
            self._last_anim_ok = False
            self._last_anim_superseded = False
            return False
        self._upload_gen += 1
        my_gen = self._upload_gen
        cmds = protocol.build_animation_commands(anim_bytes)
        async with self._write_lock:
            if not self.connected:
                self._last_anim_ok = False
                self._last_anim_superseded = False
                return False
            if my_gen != self._upload_gen:
                self._last_anim_ok = False
                self._last_anim_superseded = True
                return False
            self._last_anim_superseded = False
            try:
                for idx, (op, payload) in enumerate(cmds):
                    if my_gen != self._upload_gen or not self.connected:
                        superseded = self.connected and my_gen != self._upload_gen
                        await self._abort_animation_locked()
                        self._last_anim_ok = False
                        self._last_anim_superseded = superseded
                        return False
                    ok = await self._send_locked(op, payload, timeout=4.0)
                    if not ok and op == protocol.OP_ANIMATION and my_gen == self._upload_gen and self.connected:
                        if self._use_wwr and self._can_write_resp:
                            log.warning(
                                "Retrying animation packet %d/%d after ACK failure (demoting WWR -> Write-With-Response, chunk=20)",
                                idx + 1,
                                len(cmds),
                            )
                            self._apply_write_mode(False)
                        else:
                            log.warning("Retrying animation packet %d/%d after ACK failure", idx + 1, len(cmds))
                        await asyncio.sleep(0.2)
                        if my_gen != self._upload_gen or not self.connected:
                            superseded = self.connected and my_gen != self._upload_gen
                            await self._abort_animation_locked()
                            self._last_anim_ok = False
                            self._last_anim_superseded = superseded
                            return False
                        ok = await self._send_locked(op, payload, timeout=4.0)
                    if not ok:
                        superseded = self.connected and my_gen != self._upload_gen
                        await self._abort_animation_locked()
                        self._last_anim_ok = False
                        self._last_anim_superseded = superseded
                        return False
                    if inter_packet_delay > 0 and idx < len(cmds) - 1:
                        await asyncio.sleep(inter_packet_delay)
                self._last_anim_ok = True
                self._last_anim_superseded = False
                return True
            except asyncio.CancelledError:
                await self._abort_animation_locked()
                self._last_anim_ok = False
                self._last_anim_superseded = False
                raise
            except Exception as exc:
                log.warning("Animation upload error: %s", exc)
                await self._abort_animation_locked()
                self._last_anim_ok = False
                self._last_anim_superseded = False
                return False

    async def save_slot(self, slot: int, anim_bytes: bytes) -> bool:
        if not self.connected:
            return False
        cmds = protocol.build_slot_commands(slot, anim_bytes)
        async with self._write_lock:
            if not self.connected:
                return False
            for idx, (op, payload) in enumerate(cmds):
                if not self.connected:
                    return False
                ok = await self._send_locked(op, payload, timeout=4.0)
                if not ok:
                    return False
                await asyncio.sleep(0.15 if idx == 0 else 0.04)
            return True
