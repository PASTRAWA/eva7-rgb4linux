"""Pure-Python Linux hidraw driver for GamePower EVA 7 (VID 1A2C, PID 2002).

Protocol reverse-engineered directly from DeviceDriver.exe v1.0.4.4:
  - MI_02 (input2, Usage Page 0xFF00, 64-byte IN/OUT):
      * 0x88: Select built-in lighting mode
      * 0x89: Set mode parameters (speed, direction, colorful, RGB, brightness)
      * 0x8B: Write persistent per-key LED table (8 chunks -> 440 bytes, Mode 11)
      * 0xF0 0xF4 0x01: Enter real-time per-key streaming mode
      * 0xFF 0xFE 0xAA 0xFF: Factory reset
  - MI_03 (input3, Usage Page 0xFF00, 64-byte IN/OUT):
      * 0xF1: Stream live per-key RGB frame (8 chunks -> 450 bytes)

Each Linux hidraw write is 65 bytes: [0x00 (unnumbered report ID)] + 64-byte payload.
"""

from dataclasses import dataclass
import glob
import os
import time
from typing import Dict, List, Optional, Tuple

VID_HEX = "00001A2C"
PID_WIRED_HEX = "00002002"
PID_WIRELESS_HEX = "00007FFF"

RGB = Tuple[int, int, int]

# Hardware built-in lighting modes (mode_id -> metadata)
HW_MODES: Dict[str, dict] = {
    "always-on":       {"id": 1,  "label": "Sabit Renk (Always On)",        "color": True,  "speed": False, "dir": False, "colorful": False},
    "heartbeat":       {"id": 2,  "label": "Nefes / Kalp Atışı (Heartbeat)","color": True,  "speed": True,  "dir": False, "colorful": True},
    "lightning":       {"id": 3,  "label": "Şimşek (Lightning)",            "color": True,  "speed": True,  "dir": False, "colorful": True},
    "no-trace":        {"id": 4,  "label": "Karda İz (No Trace on Snow)",   "color": True,  "speed": True,  "dir": False, "colorful": True},
    "rotating-storm":  {"id": 5,  "label": "Dönen Fırtına (Rotating Storm)","color": False, "speed": True,  "dir": True,  "colorful": False},
    "starry-dots":     {"id": 6,  "label": "Yıldızlı Noktalar (Starry)",    "color": True,  "speed": True,  "dir": False, "colorful": True},
    "spectrum":        {"id": 7,  "label": "Spektrum (Spectrum)",           "color": False, "speed": True,  "dir": False, "colorful": False},
    "shock-wave":      {"id": 8,  "label": "Şok Dalgası (Shock Wave)",      "color": True,  "speed": True,  "dir": False, "colorful": True},
    "almost-triggered":{"id": 9,  "label": "Tepkili (Almost Triggered)",    "color": True,  "speed": True,  "dir": False, "colorful": True},
    "horse-running":   {"id": 10, "label": "Koşan Dalga (Horse Running)",   "color": False, "speed": True,  "dir": True,  "colorful": False},
    "custom":          {"id": 11, "label": "Özel Tuş Haritası (Flash)",     "color": False, "speed": False, "dir": False, "colorful": False},
}


class Eva7Error(RuntimeError):
    """Base error for EVA 7 device operations."""


class Eva7PermissionError(Eva7Error):
    """Raised when hidraw nodes exist but lack user RW permissions."""


class Eva7NotFoundError(Eva7Error):
    """Raised when the EVA 7 wired HID interfaces cannot be located."""


@dataclass
class DeviceNodes:
    mi02: Optional[str] = None
    mi03: Optional[str] = None
    kbd_boot: Optional[str] = None
    kbd_nkro: Optional[str] = None
    dongle: Optional[str] = None


def discover_nodes() -> DeviceNodes:
    """Auto-detect GamePower EVA 7 hidraw interfaces via sysfs."""
    nodes = DeviceNodes()
    paths = sorted(
        glob.glob("/sys/class/hidraw/hidraw*"),
        key=lambda p: int(p.split("hidraw")[-1]),
    )
    for sysfs in paths:
        try:
            with open(os.path.join(sysfs, "device", "uevent"), "r", encoding="utf-8", errors="ignore") as f:
                uevent = f.read()
            with open(os.path.join(sysfs, "device", "report_descriptor"), "rb") as f:
                rd = f.read(4)
        except OSError:
            continue

        dev_path = "/dev/" + os.path.basename(sysfs)
        hid_id = ""
        hid_phys = ""
        for line in uevent.splitlines():
            if line.startswith("HID_ID="):
                hid_id = line.split("=", 1)[1].upper()
            elif line.startswith("HID_PHYS="):
                hid_phys = line.split("=", 1)[1].lower()

        if VID_HEX in hid_id and PID_WIRED_HEX in hid_id:
            if rd.startswith(b"\x06\x00\xff"):
                if hid_phys.endswith("/input2"):
                    nodes.mi02 = dev_path
                elif hid_phys.endswith("/input3"):
                    nodes.mi03 = dev_path
                elif nodes.mi02 is None:
                    nodes.mi02 = dev_path
                elif nodes.mi03 is None:
                    nodes.mi03 = dev_path
            elif hid_phys.endswith("/input0"):
                nodes.kbd_boot = dev_path
            elif hid_phys.endswith("/input1"):
                nodes.kbd_nkro = dev_path
        elif VID_HEX in hid_id and PID_WIRELESS_HEX in hid_id and rd.startswith(b"\x06\x01\xff"):
            nodes.dongle = dev_path

    return nodes


def _clamp(val: int, lo: int = 0, hi: int = 255) -> int:
    return max(lo, min(hi, int(val)))


def _make_report(payload: bytes) -> bytes:
    """Build a 65-byte hidraw report: Report ID 0x00 + 64-byte zero-padded payload."""
    if len(payload) > 64:
        raise ValueError(f"Payload too large: {len(payload)} > 64")
    return b"\x00" + payload + b"\x00" * (64 - len(payload))


class Eva7Keyboard:
    """Direct hidraw controller for the GamePower EVA 7 keyboard."""

    def __init__(self, mi02_path: Optional[str] = None, mi03_path: Optional[str] = None):
        self.nodes = discover_nodes()
        if mi02_path:
            self.nodes.mi02 = mi02_path
        if mi03_path:
            self.nodes.mi03 = mi03_path
        self._fd_mi02: Optional[int] = None
        self._fd_mi03: Optional[int] = None
        self._streaming_active: bool = False
        self._hw_brightness_ready: bool = False
        self._last_stream_ts: float = 0.0
        # Reusable zero-allocation streaming buffers & dirty-frame cache
        self._frame_buf = bytearray(600)
        self._last_sent_buf = bytearray()
        self._report_buf = bytearray(65)

    def open(self) -> None:
        if not self.nodes.mi02:
            if self.nodes.dongle:
                raise Eva7NotFoundError(
                    "EVA 7 kablolu (1a2c:2002) bulunamadı; yalnızca 2.4GHz alıcı (1a2c:7fff) görünüyor. "
                    "RGB kontrolü için klavyeyi USB kablosuyla bağlayın."
                )
            raise Eva7NotFoundError(
                "GamePower EVA 7 (1a2c:2002) bulunamadı. Klavyenin USB ile bağlı olduğundan emin olun."
            )

        self._fd_mi02 = self._open_node(self.nodes.mi02)
        if self.nodes.mi03:
            self._fd_mi03 = self._open_node(self.nodes.mi03)

    def _open_node(self, path: str) -> int:
        try:
            return os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError as exc:
            raise Eva7PermissionError(
                f"{path} cihazına yazma izni yok. Önce udev kuralını kurun:\n"
                f"  sudo ./install.sh  (70-gamepower-eva7.rules kuralını kurar)"
            ) from exc
        except OSError as exc:
            raise Eva7Error(f"{path} açılamadı: {exc}") from exc

    def close(self) -> None:
        for attr in ("_fd_mi02", "_fd_mi03"):
            fd = getattr(self, attr)
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                setattr(self, attr, None)
        self._streaming_active = False
        self._hw_brightness_ready = False
        self._last_stream_ts = 0.0
        self._last_sent_buf = bytearray()

    def __enter__(self) -> "Eva7Keyboard":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _write(self, fd: int, payload: bytes) -> None:
        report = _make_report(payload)
        try:
            os.write(fd, report)
        except OSError:
            time.sleep(0.01)
            os.write(fd, report)

    def _ensure_mi02(self) -> int:
        if self._fd_mi02 is None:
            self.open()
        assert self._fd_mi02 is not None
        return self._fd_mi02

    def _ensure_mi03(self) -> int:
        if self._fd_mi03 is None:
            if self._fd_mi02 is None:
                self.open()
        if self._fd_mi03 is None:
            raise Eva7NotFoundError("Canlı RGB akışı için MI_03 (input3) arayüzü bulunamadı.")
        return self._fd_mi03

    # --- Built-in hardware modes (0x88 / 0x89) ---

    def set_hw_mode(
        self,
        mode_id: int,
        color: RGB = (255, 255, 255),
        brightness: int = 200,
        speed: int = 4,
        direction: int = 0,
        colorful: bool = False,
    ) -> None:
        """Select built-in lighting mode (0x88) and apply parameters (0x89)."""
        fd = self._ensure_mi02()
        self._streaming_active = False
        self._hw_brightness_ready = False
        self._last_stream_ts = 0.0
        self._last_sent_buf = bytearray()

        # 0x88: Set lighting mode
        self._write(fd, bytes([0x88, 0x00, _clamp(mode_id, 1, 25)]))
        time.sleep(0.025)

        # 0x89: Set mode parameters
        flags = (
            ((1 if colorful else 0) << 7)
            | ((_clamp(direction, 0, 3) & 0x03) << 4)
            | (_clamp(speed, 0, 5) & 0x0F)
        )
        r, g, b = (_clamp(c) for c in color)
        br = _clamp(brightness)
        self._write(fd, bytes([0x89, 0x00, flags, r, g, b, br]))
        self._hw_brightness_ready = br > 0

    def set_hw_params(
        self,
        color: RGB = (255, 255, 255),
        brightness: int = 200,
        speed: int = 4,
        direction: int = 0,
        colorful: bool = False,
    ) -> None:
        """Update parameters of the currently active hardware mode without re-selecting mode."""
        fd = self._ensure_mi02()
        flags = (
            ((1 if colorful else 0) << 7)
            | ((_clamp(direction, 0, 3) & 0x03) << 4)
            | (_clamp(speed, 0, 5) & 0x0F)
        )
        r, g, b = (_clamp(c) for c in color)
        br = _clamp(brightness)
        self._write(fd, bytes([0x89, 0x00, flags, r, g, b, br]))
        self._hw_brightness_ready = br > 0

    # --- Persistent per-key RGB saved in onboard flash (Mode 11 + 0x8B) ---

    def save_per_key(
        self,
        led_colors: Dict[int, RGB],
        brightness: int = 255,
        activate_custom_mode: bool = True,
    ) -> None:
        """Upload per-key RGB map to onboard memory (0x8B) and optionally activate Mode 11."""
        fd = self._ensure_mi02()
        self._streaming_active = False
        self._hw_brightness_ready = False
        self._last_stream_ts = 0.0
        self._last_sent_buf = bytearray()

        # Build 600-byte (150 * 4) buffer; 8 packets cover 440 bytes (LEDs 0..109)
        buf = bytearray(600)
        for led, (r, g, b) in led_colors.items():
            if 0 <= led < 150:
                off = led * 4
                buf[off] = _clamp(r)
                buf[off + 1] = _clamp(g)
                buf[off + 2] = _clamp(b)
                buf[off + 3] = 0xFF

        if activate_custom_mode:
            self.set_hw_mode(11, color=(255, 255, 255), brightness=brightness)
            time.sleep(0.025)

        for chunk_idx in range(8):
            offset = chunk_idx * 60
            length = 0x14 if chunk_idx == 7 else 0x3C
            header = bytes([0x8B, length, offset & 0xFF, (offset >> 8) & 0xFF])
            payload = header + bytes(buf[offset : offset + 60])
            time.sleep(0.002)
            self._write(fd, payload)

    # --- Real-time per-key RGB streaming (MI_02 0xF0 0xF4 0x01 + MI_03 0xF1) ---

    def enter_streaming_mode(self) -> None:
        """Switch firmware into real-time direct per-key streaming mode.

        Ensures hardware master brightness is awake (>0) once per session so
        incoming 0xF1 frames light up immediately even after lock-screen off
        (brightness=0) or USB suspend/resume.
        """
        fd = self._ensure_mi02()
        if not self._hw_brightness_ready:
            self.set_hw_mode(1, color=(0, 0, 0), brightness=255)
            time.sleep(0.03)
        self._write(fd, bytes([0xF0, 0xF4, 0x01]))
        self._streaming_active = True
        self._last_stream_ts = time.monotonic()
        self._last_sent_buf = bytearray()
        time.sleep(0.005)

    def stream_frame(self, led_colors: Dict[int, RGB], brightness: int = 255) -> None:
        """Push a full 88-key RGB frame over MI_03 (0xF1) for real-time animations.

        Skips redundant USB writes when the frame is identical to the previous frame,
        sending only a lightweight ~1 Hz keepalive so the EVA 7 streaming watchdog stays active.
        """
        now = time.monotonic()
        need_reenter = not self._streaming_active or (now - self._last_stream_ts) > 1.2

        scale = _clamp(brightness) / 255.0
        buf = self._frame_buf
        buf[:] = b"\x00" * 600
        if scale >= 0.999:
            for led, (r, g, b) in led_colors.items():
                if 0 <= led < 150:
                    off = led * 4
                    buf[off] = 255 if r > 255 else (0 if r < 0 else int(r))
                    buf[off + 1] = 255 if g > 255 else (0 if g < 0 else int(g))
                    buf[off + 2] = 255 if b > 255 else (0 if b < 0 else int(b))
                    buf[off + 3] = 0xFF
        else:
            for led, (r, g, b) in led_colors.items():
                if 0 <= led < 150:
                    off = led * 4
                    ri = int(r * scale)
                    gi = int(g * scale)
                    bi = int(b * scale)
                    buf[off] = 255 if ri > 255 else (0 if ri < 0 else ri)
                    buf[off + 1] = 255 if gi > 255 else (0 if gi < 0 else gi)
                    buf[off + 2] = 255 if bi > 255 else (0 if bi < 0 else bi)
                    buf[off + 3] = 0xFF

        # Dirty-frame skip: if identical to last sent frame and within 0.45s keepalive window, skip USB I/O
        if not need_reenter and self._last_sent_buf == buf and (now - self._last_stream_ts) < 0.45:
            return

        if need_reenter:
            self.enter_streaming_mode()
        fd3 = self._ensure_mi03()

        rep = self._report_buf
        rep[0] = 0x00
        rep[1] = 0xF1
        for chunk_idx in range(8):
            offset = chunk_idx * 60
            rep[2] = 0x1E if chunk_idx == 7 else 0x3C
            rep[3] = offset & 0xFF
            rep[4] = (offset >> 8) & 0xFF
            rep[5:65] = buf[offset : offset + 60]
            # USB Full-Speed HID interrupt endpoint requires >= 1 ms between consecutive 64B chunks
            time.sleep(0.001)
            try:
                os.write(fd3, rep)
            except OSError:
                time.sleep(0.01)
                os.write(fd3, rep)

        self._last_sent_buf[:] = buf
        self._last_stream_ts = time.monotonic()

    def factory_reset(self) -> None:
        """Reset keyboard lighting/config to factory defaults (FF FE AA FF)."""
        fd = self._ensure_mi02()
        self._streaming_active = False
        self._hw_brightness_ready = False
        self._last_stream_ts = 0.0
        self._last_sent_buf = bytearray()
        self._write(fd, bytes([0xFF, 0xFE, 0xAA, 0xFF]))
