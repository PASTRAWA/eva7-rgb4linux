"""Real-time Screen Ambilight (Screen Sync) capture & 88-key mapper for GamePower EVA 7.

Capture backends (auto-selected):
  1. Wayland (KDE Plasma / GNOME / Hyprland): XDG Desktop Portal ScreenCast
     (`org.freedesktop.portal.ScreenCast` via GDBus with `persist_mode=2` restore token)
     + GStreamer `pipewiresrc -> videorate -> videoscale -> videoconvert -> fdsink`
     streaming ultra-lightweight 24x12 RGB frames (864 bytes/frame, ~0% CPU).
  2. X11 fallback: `ffmpeg -f x11grab` downscaled to 24x12 RGB24 rawvideo pipe.
  3. Last-resort fallback: KDE `spectacle -b -n` periodic capture if neither pipe works.
"""

import colorsys
import json
import os
import random
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Dict, List, Optional, Tuple

from .keymap import KEYS, KEY_NORM_POS
from .protocol import RGB

GRID_W = 24
GRID_H = 12
FRAME_BYTES = GRID_W * GRID_H * 3

CONFIG_DIR = os.path.expanduser("~/.config/eva7-rgb")
TOKEN_PATH = os.path.join(CONFIG_DIR, "screencast_token.json")


AMBILIGHT_MODES: Dict[str, dict] = {
    "full-screen": {
        "label": "Tam Ekran 2D (Full Screen)",
        "desc": "Tüm ekranı 2D olarak 88 tuşa birebir yansıtır (sol->sol, üst->F tuşları)",
    },
    "bottom-edge": {
        "label": "Alt Kenar (Monitör Devamı)",
        "desc": "Ekranın alt %45'lik kısmını klavyeye uzantı gibi yansıtır (oyunlar için ideal)",
    },
    "edge-glow": {
        "label": "Çerçeve Yansıması (Edge Aura)",
        "desc": "Ekranın dış kenarlarındaki renkleri klasik Ambilight TV gibi klavyeye dağıtır",
    },
    "dominant": {
        "label": "Baskın Renk (Sinema Modu)",
        "desc": "Ekrandaki en canlı baskın rengi çıkarıp tüm klavyeye yumuşak atmosfer yayar",
    },
}


class ScreenCaptureError(RuntimeError):
    """Raised when screen capture cannot be started or loses its stream."""


def load_restore_token() -> Optional[str]:
    try:
        with open(TOKEN_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        tok = data.get("restore_token")
        return str(tok) if tok else None
    except (OSError, json.JSONDecodeError, AttributeError):
        return None


def save_restore_token(token: Optional[str]) -> None:
    if not token:
        return
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(TOKEN_PATH, "w", encoding="utf-8") as f:
            json.dump({"restore_token": str(token)}, f, indent=2)
    except OSError:
        pass


def clear_restore_token() -> None:
    try:
        if os.path.exists(TOKEN_PATH):
            os.remove(TOKEN_PATH)
    except OSError:
        pass


def _is_wayland_session() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _boost_color(r: float, g: float, b: float, saturation: float, gamma: float = 1.15) -> RGB:
    """Enhance screen RGB for LED punchiness (boosts washed-out greys & applies perceptual gamma)."""
    rf = max(0.0, min(1.0, r / 255.0))
    gf = max(0.0, min(1.0, g / 255.0))
    bf = max(0.0, min(1.0, b / 255.0))
    h, s, v = colorsys.rgb_to_hsv(rf, gf, bf)
    # Apply gentle gamma so dark scenes stay dark while bright highlights pop
    v = pow(v, gamma)
    s = max(0.0, min(1.0, s * saturation))
    nr, ng, nb = colorsys.hsv_to_rgb(h, s, v)
    return (
        max(0, min(255, int(round(nr * 255.0)))),
        max(0, min(255, int(round(ng * 255.0)))),
        max(0, min(255, int(round(nb * 255.0)))),
    )


def _sample_grid_bilinear(grid: bytes, w: int, h: int, u: float, v: float) -> Tuple[float, float, float]:
    """Bilinearly sample an RGB24 byte grid at normalized coordinates (u, v) in [0, 1]."""
    fx = max(0.0, min(float(w - 1), u * (w - 1)))
    fy = max(0.0, min(float(h - 1), v * (h - 1)))
    x0 = int(fx)
    y0 = int(fy)
    x1 = min(w - 1, x0 + 1)
    y1 = min(h - 1, y0 + 1)
    tx = fx - x0
    ty = fy - y0

    i00 = (y0 * w + x0) * 3
    i10 = (y0 * w + x1) * 3
    i01 = (y1 * w + x0) * 3
    i11 = (y1 * w + x1) * 3

    w00 = (1.0 - tx) * (1.0 - ty)
    w10 = tx * (1.0 - ty)
    w01 = (1.0 - tx) * ty
    w11 = tx * ty

    r = grid[i00] * w00 + grid[i10] * w10 + grid[i01] * w01 + grid[i11] * w11
    g = grid[i00 + 1] * w00 + grid[i10 + 1] * w10 + grid[i01 + 1] * w01 + grid[i11 + 1] * w11
    b = grid[i00 + 2] * w00 + grid[i10 + 2] * w10 + grid[i01 + 2] * w01 + grid[i11 + 2] * w11
    return r, g, b


class _PortalScreenCastSession:
    """Manages an XDG Desktop Portal ScreenCast session over GDBus (thread-safe GLib context)."""

    PORTAL_BUS = "org.freedesktop.portal.Desktop"
    PORTAL_PATH = "/org/freedesktop/portal/desktop"
    SC_IFACE = "org.freedesktop.portal.ScreenCast"
    REQ_IFACE = "org.freedesktop.portal.Request"
    SES_IFACE = "org.freedesktop.portal.Session"

    def __init__(self, force_prompt: bool = False):
        self._force_prompt = force_prompt
        self._conn = None
        self._session_handle: Optional[str] = None
        self.pw_fd: Optional[int] = None
        self.node_id: Optional[int] = None

    def open(self, timeout_sec: float = 45.0) -> Tuple[int, int]:
        try:
            from gi.repository import Gio, GLib
        except Exception as exc:
            raise ScreenCaptureError(f"PyGObject (Gio/GLib) bulunamadı: {exc}") from exc

        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        try:
            conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._conn = conn
            sender = conn.get_unique_name().lstrip(":").replace(".", "_")

            def call_portal_request(
                method: str,
                prefix_sig: str,
                prefix_args: Tuple,
                opts: Dict[str, GLib.Variant],
            ) -> Tuple[int, dict]:
                token = f"eva7_{random.randint(100000, 999999)}"
                req_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
                result_box: List[Tuple[int, dict]] = []
                loop = GLib.MainLoop.new(ctx, False)

                def _on_response(_c, _s, _p, _i, _sig, parameters):
                    code, results = parameters.unpack()
                    result_box.append((int(code), dict(results)))
                    loop.quit()

                sub_id = conn.signal_subscribe(
                    self.PORTAL_BUS,
                    self.REQ_IFACE,
                    "Response",
                    req_path,
                    None,
                    Gio.DBusSignalFlags.NONE,
                    _on_response,
                )

                req_opts = dict(opts)
                req_opts["handle_token"] = GLib.Variant("s", token)
                arg_var = GLib.Variant(f"({prefix_sig}a{{sv}})", (*prefix_args, req_opts))

                timer_id = GLib.timeout_add(int(timeout_sec * 1000), lambda: (loop.quit(), False)[1])
                try:
                    conn.call_sync(
                        self.PORTAL_BUS,
                        self.PORTAL_PATH,
                        self.SC_IFACE,
                        method,
                        arg_var,
                        None,
                        Gio.DBusCallFlags.NONE,
                        15000,
                        None,
                    )
                    if not result_box:
                        loop.run()
                finally:
                    GLib.source_remove(timer_id)
                    conn.signal_unsubscribe(sub_id)

                if not result_box:
                    raise ScreenCaptureError(f"Ekran paylaşım izni zaman aşımına uğradı ({method}).")
                return result_box[0]

            # 1) CreateSession
            ses_tok = f"eva7_s_{random.randint(100000, 999999)}"
            code, res = call_portal_request(
                "CreateSession",
                "",
                (),
                {"session_handle_token": GLib.Variant("s", ses_tok)},
            )
            if code != 0 or "session_handle" not in res:
                raise ScreenCaptureError("Ekran paylaşım oturumu oluşturulamadı (iptal edildi veya reddedildi).")
            self._session_handle = str(res["session_handle"])

            # 2) SelectSources (monitor=1, persist_mode=2 so KDE remembers permission!)
            sel_opts: Dict[str, GLib.Variant] = {
                "types": GLib.Variant("u", 1),          # 1 = Monitor
                "multiple": GLib.Variant("b", False),
                "cursor_mode": GLib.Variant("u", 1),    # 1 = Hidden cursor
                "persist_mode": GLib.Variant("u", 2),   # 2 = Persist until explicitly revoked
            }
            saved_tok = None if self._force_prompt else load_restore_token()
            if saved_tok:
                sel_opts["restore_token"] = GLib.Variant("s", saved_tok)

            code, _ = call_portal_request(
                "SelectSources",
                "o",
                (self._session_handle,),
                sel_opts,
            )
            if code != 0:
                raise ScreenCaptureError("Ekran kaynağı seçimi iptal edildi.")

            # 3) Start
            code, res = call_portal_request(
                "Start",
                "os",
                (self._session_handle, ""),
                {},
            )
            if code != 0:
                # If a stale restore_token caused rejection, clear it so next click prompts fresh
                if saved_tok:
                    clear_restore_token()
                raise ScreenCaptureError("Ekran paylaşımı kullanıcı tarafından iptal edildi.")

            if res.get("restore_token"):
                save_restore_token(res["restore_token"])

            streams = res.get("streams") or []
            if not streams:
                raise ScreenCaptureError("Portal geçerli bir ekran akışı döndürmedi.")
            self.node_id = int(streams[0][0])

            # 4) OpenPipeWireRemote -> returns Unix FD for pipewiresrc
            reply_var, out_fds = conn.call_with_unix_fd_list_sync(
                self.PORTAL_BUS,
                self.PORTAL_PATH,
                self.SC_IFACE,
                "OpenPipeWireRemote",
                GLib.Variant("(oa{sv})", (self._session_handle, {})),
                GLib.VariantType.new("(h)"),
                Gio.DBusCallFlags.NONE,
                10000,
                None,
                None,
            )
            fd_idx = int(reply_var.unpack()[0])
            self.pw_fd = out_fds.steal_fds()[fd_idx]
            os.set_inheritable(self.pw_fd, True)
            return self.pw_fd, self.node_id
        except ScreenCaptureError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise ScreenCaptureError(f"Wayland ScreenCast portal hatası: {exc}") from exc
        finally:
            ctx.pop_thread_default()

    def close(self) -> None:
        if self.pw_fd is not None:
            try:
                os.close(self.pw_fd)
            except OSError:
                pass
            self.pw_fd = None
        if self._conn is not None and self._session_handle:
            try:
                from gi.repository import Gio
                self._conn.call_sync(
                    self.PORTAL_BUS,
                    self._session_handle,
                    self.SES_IFACE,
                    "Close",
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    2000,
                    None,
                )
            except Exception:
                pass
        self._session_handle = None
        self._conn = None


class ScreenAmbilightCapture:
    """Background screen frame capturer outputting fixed 24x12 RGB24 frames."""

    def __init__(self, fps: int = 24, force_prompt: bool = False):
        self.fps = max(5, min(30, int(fps)))
        self.force_prompt = force_prompt
        self._lock = threading.Lock()
        self._latest: bytes = bytes(FRAME_BYTES)
        self._has_frame = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen] = None
        self._portal: Optional[_PortalScreenCastSession] = None
        self.backend_name: str = ""
        self.error: Optional[str] = None

    def get_grid(self) -> Tuple[bytes, bool]:
        with self._lock:
            return self._latest, self._has_frame

    def start(self) -> None:
        self.stop()
        self._stop.clear()
        self.error = None
        self._has_frame = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        # 1) Wayland Portal + GStreamer pipewiresrc (primary, smooth 24-30 FPS!)
        if _is_wayland_session() and shutil.which("gst-launch-1.0"):
            try:
                self._run_wayland_portal()
                return
            except ScreenCaptureError as exc:
                # If user explicitly cancelled portal dialog, don't fall back silently
                msg = str(exc)
                if "iptal" in msg.lower() or "reddedildi" in msg.lower():
                    self.error = msg
                    return
                # Otherwise try spectacle fallback on KDE if available
                if shutil.which("spectacle"):
                    self._run_spectacle_fallback()
                    return
                self.error = msg
                return

        # 2) X11 ffmpeg x11grab fallback
        if os.environ.get("DISPLAY") and shutil.which("ffmpeg"):
            try:
                self._run_x11_ffmpeg()
                return
            except ScreenCaptureError as exc:
                self.error = str(exc)
                return

        # 3) KDE spectacle periodic fallback
        if shutil.which("spectacle"):
            self._run_spectacle_fallback()
            return

        self.error = "Desteklenen ekran yakalama aracı bulunamadı (gst-launch-1.0 + pipewiresrc veya ffmpeg gerekli)."

    def _run_wayland_portal(self) -> None:
        portal = _PortalScreenCastSession(force_prompt=self.force_prompt)
        self._portal = portal
        pw_fd, node_id = portal.open()
        if self._stop.is_set():
            portal.close()
            return

        cmd = [
            "gst-launch-1.0",
            "-q",
            "pipewiresrc",
            f"fd={pw_fd}",
            f"path={node_id}",
            "do-timestamp=true",
            "keepalive-time=100",
            "!",
            "videorate",
            "!",
            f"video/x-raw,framerate={self.fps}/1",
            "!",
            "videoscale",
            "!",
            "videoconvert",
            "!",
            f"video/x-raw,format=RGB,width={GRID_W},height={GRID_H}",
            "!",
            "fdsink",
            "fd=1",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                pass_fds=(pw_fd,),
                bufsize=FRAME_BYTES * 2,
            )
        except OSError as exc:
            portal.close()
            raise ScreenCaptureError(f"GStreamer başlatılamadı: {exc}") from exc

        self._proc = proc
        self.backend_name = "Wayland PipeWire"
        self._read_raw_stream(proc)

    def _run_x11_ffmpeg(self) -> None:
        display = os.environ.get("DISPLAY", ":0")
        cmd = [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "x11grab",
            "-framerate",
            str(self.fps),
            "-i",
            display,
            "-vf",
            f"scale={GRID_W}:{GRID_H}:flags=area",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=FRAME_BYTES * 2,
            )
        except OSError as exc:
            raise ScreenCaptureError(f"ffmpeg x11grab başlatılamadı: {exc}") from exc

        self._proc = proc
        self.backend_name = "X11 ffmpeg"
        self._read_raw_stream(proc)

    def _run_spectacle_fallback(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.error = "Spectacle fallback için Pillow (python-pillow) gerekli."
            return
        self.backend_name = "KDE Spectacle"
        tmp_path = os.path.join(tempfile.gettempdir(), f"eva7_ambi_{os.getpid()}.jpg")
        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                res = subprocess.run(
                    ["spectacle", "-b", "-n", "-o", tmp_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3.0,
                )
                if res.returncode == 0 and os.path.exists(tmp_path):
                    try:
                        img = Image.open(tmp_path).convert("RGB").resize((GRID_W, GRID_H), Image.Resampling.BILINEAR)
                        raw = img.tobytes()
                        if len(raw) == FRAME_BYTES:
                            with self._lock:
                                self._latest = raw
                                self._has_frame = True
                    except Exception:
                        pass
                dt = time.monotonic() - t0
                if dt < 0.12:
                    self._stop.wait(0.12 - dt)
        finally:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass

    def _read_raw_stream(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        buf = bytearray()
        try:
            while not self._stop.is_set():
                chunk = proc.stdout.read(FRAME_BYTES - len(buf))
                if not chunk:
                    if not self._stop.is_set():
                        err_txt = ""
                        if proc.stderr:
                            try:
                                err_txt = proc.stderr.read().decode("utf-8", errors="ignore").strip()
                            except Exception:
                                pass
                        self.error = err_txt or "Ekran yakalama akışı kapandı."
                    break
                buf.extend(chunk)
                if len(buf) >= FRAME_BYTES:
                    frame_bytes = bytes(buf[:FRAME_BYTES])
                    del buf[:FRAME_BYTES]
                    with self._lock:
                        self._latest = frame_bytes
                        self._has_frame = True
        finally:
            self._terminate_proc()
            if self._portal is not None:
                self._portal.close()
                self._portal = None

    def _terminate_proc(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def stop(self) -> None:
        self._stop.set()
        self._terminate_proc()
        if self._portal is not None:
            self._portal.close()
            self._portal = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def __enter__(self) -> "ScreenAmbilightCapture":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()


def _precompute_bilinear_weights(mode: str) -> List[Tuple[int, int, int, int, int, float, float, float, float]]:
    """Precompute bilinear sample indices & weights for all 88 keys once at startup."""
    table: List[Tuple[int, int, int, int, int, float, float, float, float]] = []
    for k in KEYS:
        nx, ny = KEY_NORM_POS[k.led]
        if mode == "bottom-edge":
            u, v = nx, 0.55 + ny * 0.45
        elif mode == "edge-glow":
            dx = nx - 0.5
            dy = ny - 0.5
            scale = max(abs(dx), abs(dy), 1e-4)
            u = 0.5 + (dx / scale) * 0.46
            v = 0.5 + (dy / scale) * 0.46
        else:
            u, v = nx, ny
        fx = max(0.0, min(float(GRID_W - 1), u * (GRID_W - 1)))
        fy = max(0.0, min(float(GRID_H - 1), v * (GRID_H - 1)))
        x0 = int(fx)
        y0 = int(fy)
        x1 = min(GRID_W - 1, x0 + 1)
        y1 = min(GRID_H - 1, y0 + 1)
        tx = fx - x0
        ty = fy - y0
        table.append((
            k.led,
            (y0 * GRID_W + x0) * 3,
            (y0 * GRID_W + x1) * 3,
            (y1 * GRID_W + x0) * 3,
            (y1 * GRID_W + x1) * 3,
            (1.0 - tx) * (1.0 - ty),
            tx * (1.0 - ty),
            (1.0 - tx) * ty,
            tx * ty,
        ))
    return table


_BILINEAR_TABLES = {
    m: _precompute_bilinear_weights(m) for m in ("full-screen", "bottom-edge", "edge-glow")
}


class AmbilightEngine:
    """Maps a 24x12 RGB24 screen grid smoothly onto the 88 EVA 7 keys."""

    def __init__(
        self,
        mode: str = "full-screen",
        saturation: float = 1.5,
        smoothing: float = 0.45,
        min_glow: float = 0.04,
    ):
        self.mode = mode if mode in AMBILIGHT_MODES else "full-screen"
        self.saturation = max(0.5, min(2.8, float(saturation)))
        self.smoothing = max(0.0, min(0.92, float(smoothing)))
        self.min_glow = max(0.0, min(0.25, float(min_glow)))
        self._prev: Dict[int, Tuple[float, float, float]] = {k.led: (0.0, 0.0, 0.0) for k in KEYS}
        self._last_grid: Optional[bytes] = None
        self._last_cfg: Tuple[str, float, float] = ("", 0.0, 0.0)
        self._last_frame: Dict[int, RGB] = {k.led: (0, 0, 0) for k in KEYS}
        self._converged: bool = False

    def _extract_dominant(self, grid: bytes) -> Tuple[float, float, float]:
        """Find the richest vibrant screen color (weighting saturation & brightness over flat greys)."""
        best_r, best_g, best_b = 0.0, 0.0, 0.0
        w_sum = 0.0
        for idx in range(0, len(grid), 3):
            r, g, b = grid[idx], grid[idx + 1], grid[idx + 2]
            mx = max(r, g, b)
            mn = min(r, g, b)
            if mx < 16:
                continue
            chroma = (mx - mn) / 255.0
            luma = mx / 255.0
            weight = (0.12 + chroma * chroma * 4.5) * (0.3 + luma)
            best_r += r * weight
            best_g += g * weight
            best_b += b * weight
            w_sum += weight
        if w_sum <= 1e-6:
            return 12.0, 14.0, 22.0
        return best_r / w_sum, best_g / w_sum, best_b / w_sum

    def render(self, grid: bytes, has_frame: bool = True) -> Dict[int, RGB]:
        if not has_frame or len(grid) < FRAME_BYTES:
            return dict(self._last_frame)

        mode = self.mode
        sat = self.saturation
        cfg_key = (mode, sat, self.smoothing)
        # Fast path: identical static screen & temporal smoothing already converged -> 0% work!
        if self._converged and cfg_key == self._last_cfg and grid == self._last_grid:
            return dict(self._last_frame)

        alpha = 1.0 - self.smoothing
        floor_v = self.min_glow * 255.0
        frame: Dict[int, RGB] = {}
        max_delta = 0.0

        if mode == "dominant":
            dr, dg, db = self._extract_dominant(grid)
            br, bg, bb = _boost_color(dr, dg, db, saturation=sat)
            if floor_v > 0.0 and max(br, bg, bb) < floor_v:
                br = max(br, int(floor_v * 0.55))
                bg = max(bg, int(floor_v * 0.65))
                bb = max(bb, int(floor_v * 0.90))
            for k in KEYS:
                led = k.led
                pr, pg, pb = self._prev[led]
                nr = pr + (br - pr) * alpha
                ng = pg + (bg - pg) * alpha
                nb = pb + (bb - pb) * alpha
                d = abs(nr - pr) + abs(ng - pg) + abs(nb - pb)
                if d > max_delta:
                    max_delta = d
                self._prev[led] = (nr, ng, nb)
                frame[led] = (
                    max(0, min(255, int(round(nr)))),
                    max(0, min(255, int(round(ng)))),
                    max(0, min(255, int(round(nb)))),
                )
        else:
            table = _BILINEAR_TABLES.get(mode, _BILINEAR_TABLES["full-screen"])
            for led, i00, i10, i01, i11, w00, w10, w01, w11 in table:
                r = grid[i00] * w00 + grid[i10] * w10 + grid[i01] * w01 + grid[i11] * w11
                g = grid[i00 + 1] * w00 + grid[i10 + 1] * w10 + grid[i01 + 1] * w01 + grid[i11 + 1] * w11
                b = grid[i00 + 2] * w00 + grid[i10 + 2] * w10 + grid[i01 + 2] * w01 + grid[i11 + 2] * w11
                br, bg, bb = _boost_color(r, g, b, saturation=sat)
                if floor_v > 0.0 and max(br, bg, bb) < floor_v:
                    br = max(br, int(floor_v * 0.55))
                    bg = max(bg, int(floor_v * 0.65))
                    bb = max(bb, int(floor_v * 0.90))
                pr, pg, pb = self._prev[led]
                nr = pr + (br - pr) * alpha
                ng = pg + (bg - pg) * alpha
                nb = pb + (bb - pb) * alpha
                d = abs(nr - pr) + abs(ng - pg) + abs(nb - pb)
                if d > max_delta:
                    max_delta = d
                self._prev[led] = (nr, ng, nb)
                frame[led] = (
                    max(0, min(255, int(round(nr)))),
                    max(0, min(255, int(round(ng)))),
                    max(0, min(255, int(round(nb)))),
                )

        self._last_grid = grid
        self._last_cfg = cfg_key
        self._last_frame = frame
        self._converged = (max_delta < 0.6)
        return frame
