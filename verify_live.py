"""End-to-end live verification against the physical Divoom Ditoo Pro."""
import asyncio
import sys
from pathlib import Path

STUDIO_DIR = Path(__file__).resolve().parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import protocol  # noqa: E402
from server import StudioController  # noqa: E402
from weather_text import render_scrolling_text  # noqa: E402


async def main() -> None:
    ctrl = StudioController(enable_ble=True)
    await ctrl.start()
    try:
        for _i in range(40):
            if ctrl.ble.connected:
                break
            await asyncio.sleep(0.5)
        assert ctrl.ble.connected, f"Failed to connect: {ctrl.ble.status.message}"
        print(f"CONNECTED: {ctrl.ble.status.device_name} ({ctrl.ble.status.device_address}) FW={ctrl.ble.status.firmware} MTU={ctrl.ble.status.mtu_size} chunk={ctrl.ble.status.chunk_size}")

        w = await ctrl.refresh_weather(force=True)
        print(f"WEATHER: ok={w.ok} city={w.city} temp={w.temp_c} desc={w.description}")

        ok = await ctrl.ble.send_command(*protocol.build_brightness(75))
        print(f"BRIGHTNESS 75: {ok}")
        assert ok

        ok = await ctrl.apply_theme("cat")
        print(f"THEME cat: {ok}")
        assert ok
        await asyncio.sleep(2.5)

        ok = await ctrl.apply_clock("pastel", force=True)
        print(f"CLOCK pastel: {ok}")
        assert ok
        await asyncio.sleep(2.5)

        frames = render_scrolling_text("Привет!", (255, 130, 195), (20, 10, 32), speed_ms=85)
        ok = await ctrl._push_frames(frames)
        print(f"TEXT 'Привет!' ({len(frames)} frames): {ok}")
        assert ok
        await asyncio.sleep(3.5)

        ok = await ctrl.apply_theme("sakura")
        print(f"THEME sakura (final): {ok}")
        assert ok
        print("LIVE VERIFICATION PASSED!")
    finally:
        await ctrl.stop()


if __name__ == "__main__":
    asyncio.run(main())
