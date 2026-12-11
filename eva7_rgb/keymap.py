"""GamePower EVA 7 (88-key TKL, 1a2c:2002) physical layout, LED index map, and zones."""

from dataclasses import dataclass
from typing import Dict, List, Set


@dataclass(frozen=True)
class KeyInfo:
    led: int
    hid_usage: int
    name: str
    row: int
    col: int
    x: int
    y: int
    w: int
    h: int


# Exact 88 keys with LED indices (0..106), matrix row/col, and visual rects from kb-k600t.xml
KEYS: List[KeyInfo] = [
    # Row 0: Function row
    KeyInfo(0, 0x29, "Esc", 0, 0, 7, 38, 31, 30),
    KeyInfo(1, 0x3A, "F1", 0, 1, 71, 38, 31, 30),
    KeyInfo(2, 0x3B, "F2", 0, 2, 103, 38, 31, 30),
    KeyInfo(3, 0x3C, "F3", 0, 3, 135, 38, 31, 30),
    KeyInfo(4, 0x3D, "F4", 0, 4, 167, 38, 31, 30),
    KeyInfo(5, 0x3E, "F5", 0, 5, 216, 38, 31, 30),
    KeyInfo(6, 0x3F, "F6", 0, 6, 248, 38, 31, 30),
    KeyInfo(7, 0x40, "F7", 0, 7, 280, 38, 31, 30),
    KeyInfo(8, 0x41, "F8", 0, 8, 312, 38, 31, 30),
    KeyInfo(9, 0x42, "F9", 0, 10, 360, 38, 31, 30),
    KeyInfo(10, 0x43, "F10", 0, 11, 392, 38, 31, 30),
    KeyInfo(11, 0x44, "F11", 0, 12, 424, 38, 31, 30),
    KeyInfo(12, 0x45, "F12", 0, 13, 456, 38, 31, 30),
    KeyInfo(13, 0x46, "PrtSc", 0, 14, 498, 38, 31, 29),
    KeyInfo(14, 0x47, "ScrLk", 0, 15, 530, 38, 31, 29),
    KeyInfo(15, 0x48, "Pause", 0, 16, 562, 38, 31, 29),

    # Row 1: Number row
    KeyInfo(16, 0x35, "`~", 1, 0, 7, 79, 31, 30),
    KeyInfo(17, 0x1E, "1", 1, 1, 39, 79, 31, 30),
    KeyInfo(18, 0x1F, "2", 1, 2, 71, 79, 31, 30),
    KeyInfo(19, 0x20, "3", 1, 3, 103, 79, 31, 30),
    KeyInfo(20, 0x21, "4", 1, 4, 135, 79, 31, 30),
    KeyInfo(21, 0x22, "5", 1, 5, 167, 79, 31, 30),
    KeyInfo(22, 0x23, "6", 1, 6, 199, 79, 31, 30),
    KeyInfo(23, 0x24, "7", 1, 7, 231, 79, 31, 30),
    KeyInfo(24, 0x25, "8", 1, 8, 264, 79, 31, 30),
    KeyInfo(25, 0x26, "9", 1, 9, 296, 79, 31, 30),
    KeyInfo(26, 0x27, "0", 1, 10, 328, 79, 31, 30),
    KeyInfo(27, 0x2D, "-_", 1, 11, 360, 79, 31, 30),
    KeyInfo(28, 0x2E, "=+", 1, 12, 392, 79, 31, 30),
    KeyInfo(29, 0x2A, "Bksp", 1, 13, 424, 79, 62, 30),
    KeyInfo(30, 0x49, "Ins", 1, 14, 498, 79, 31, 27),
    KeyInfo(31, 0x4A, "Home", 1, 15, 530, 79, 31, 27),
    KeyInfo(32, 0x4B, "PgUp", 1, 16, 562, 79, 31, 27),

    # Row 2: Top alpha row
    KeyInfo(37, 0x2B, "Tab", 2, 0, 7, 111, 46, 30),
    KeyInfo(38, 0x14, "Q", 2, 1, 55, 111, 31, 30),
    KeyInfo(39, 0x1A, "W", 2, 2, 88, 111, 31, 30),
    KeyInfo(40, 0x08, "E", 2, 3, 120, 111, 31, 30),
    KeyInfo(41, 0x15, "R", 2, 4, 152, 111, 31, 30),
    KeyInfo(42, 0x17, "T", 2, 5, 184, 111, 31, 30),
    KeyInfo(43, 0x1C, "Y", 2, 6, 216, 111, 31, 30),
    KeyInfo(44, 0x18, "U", 2, 7, 248, 111, 31, 30),
    KeyInfo(45, 0x0C, "I", 2, 8, 280, 111, 31, 30),
    KeyInfo(46, 0x12, "O", 2, 9, 312, 111, 31, 30),
    KeyInfo(47, 0x13, "P", 2, 10, 344, 111, 31, 30),
    KeyInfo(48, 0x2F, "Ğ", 2, 11, 376, 111, 31, 30),
    KeyInfo(49, 0x30, "Ü", 2, 12, 408, 111, 31, 30),
    KeyInfo(50, 0x31, "\\|", 2, 13, 440, 111, 46, 30),
    KeyInfo(51, 0x4C, "Del", 2, 14, 498, 111, 31, 30),
    KeyInfo(52, 0x4D, "End", 2, 15, 530, 111, 31, 30),
    KeyInfo(53, 0x4E, "PgDn", 2, 16, 562, 111, 31, 30),

    # Row 3: Home row
    KeyInfo(58, 0x39, "Caps", 3, 0, 7, 143, 54, 30),
    KeyInfo(59, 0x04, "A", 3, 2, 64, 143, 31, 30),
    KeyInfo(60, 0x16, "S", 3, 3, 96, 143, 31, 30),
    KeyInfo(61, 0x07, "D", 3, 4, 128, 143, 31, 30),
    KeyInfo(62, 0x09, "F", 3, 5, 160, 143, 31, 30),
    KeyInfo(63, 0x0A, "G", 3, 6, 192, 143, 31, 30),
    KeyInfo(64, 0x0B, "H", 3, 7, 224, 143, 31, 30),
    KeyInfo(65, 0x0D, "J", 3, 8, 256, 143, 31, 30),
    KeyInfo(66, 0x0E, "K", 3, 9, 288, 143, 31, 30),
    KeyInfo(67, 0x0F, "L", 3, 10, 320, 143, 31, 30),
    KeyInfo(68, 0x33, "Ş", 3, 11, 352, 143, 31, 30),
    KeyInfo(69, 0x34, "İ", 3, 12, 384, 143, 31, 30),
    KeyInfo(70, 0x28, "Enter", 3, 13, 416, 143, 70, 30),

    # Row 4: Bottom alpha row
    KeyInfo(75, 0xE1, "LShift", 4, 0, 7, 175, 35, 30),
    KeyInfo(76, 0x64, "<>", 4, 1, 47, 175, 31, 30),
    KeyInfo(77, 0x1D, "Z", 4, 2, 79, 175, 31, 30),
    KeyInfo(78, 0x1B, "X", 4, 3, 111, 175, 31, 30),
    KeyInfo(79, 0x06, "C", 4, 4, 143, 175, 31, 30),
    KeyInfo(80, 0x19, "V", 4, 5, 176, 175, 31, 30),
    KeyInfo(81, 0x05, "B", 4, 6, 208, 175, 31, 30),
    KeyInfo(82, 0x11, "N", 4, 7, 240, 175, 31, 30),
    KeyInfo(83, 0x10, "M", 4, 8, 272, 175, 31, 30),
    KeyInfo(84, 0x36, "Ö", 4, 9, 304, 175, 31, 30),
    KeyInfo(85, 0x37, "Ç", 4, 10, 336, 175, 31, 30),
    KeyInfo(86, 0x38, ".,", 4, 11, 368, 175, 31, 30),
    KeyInfo(88, 0xE5, "RShift", 4, 13, 400, 175, 86, 30),
    KeyInfo(89, 0x52, "↑", 4, 14, 530, 175, 31, 30),

    # Row 5: Bottom modifier row
    KeyInfo(94, 0xE0, "LCtrl", 5, 0, 7, 207, 38, 30),
    KeyInfo(95, 0xE3, "Win", 5, 2, 47, 207, 38, 30),
    KeyInfo(96, 0xE2, "LAlt", 5, 3, 88, 207, 38, 30),
    KeyInfo(98, 0x2C, "Space", 5, 5, 128, 207, 198, 30),
    KeyInfo(100, 0xE6, "AltGr", 5, 8, 328, 207, 38, 30),
    KeyInfo(101, 0xAF, "Fn", 5, 9, 368, 207, 38, 30),
    KeyInfo(102, 0x65, "Menu", 5, 10, 408, 207, 38, 30),
    KeyInfo(103, 0xE4, "RCtrl", 5, 11, 448, 207, 38, 30),
    KeyInfo(104, 0x50, "←", 5, 12, 498, 207, 31, 30),
    KeyInfo(105, 0x51, "↓", 5, 13, 530, 207, 31, 30),
    KeyInfo(106, 0x4F, "→", 5, 14, 562, 207, 31, 30),
]

MAX_LED_INDEX = max(k.led for k in KEYS)  # 106
KEYS_BY_LED: Dict[int, KeyInfo] = {k.led: k for k in KEYS}
KEYS_BY_NAME: Dict[str, KeyInfo] = {k.name.lower(): k for k in KEYS}
HID_USAGE_TO_LED: Dict[int, int] = {k.hid_usage: k.led for k in KEYS}

# Normalized physical center coordinates (0.0 .. 1.0) for smooth 2D gradients & animations
MIN_X = min(k.x for k in KEYS)
MAX_X = max(k.x + k.w for k in KEYS)
MIN_Y = min(k.y for k in KEYS)
MAX_Y = max(k.y + k.h for k in KEYS)

KEY_NORM_POS: Dict[int, tuple] = {
    k.led: (
        ((k.x + k.w / 2.0) - MIN_X) / (MAX_X - MIN_X),
        ((k.y + k.h / 2.0) - MIN_Y) / (MAX_Y - MIN_Y),
    )
    for k in KEYS
}

# Logical key zones for easy color combinations
ZONES: Dict[str, Set[int]] = {
    "esc": {0},
    "wasd": {39, 59, 60, 61},
    "qwer": {38, 39, 40, 41},
    "arrows": {89, 104, 105, 106},
    "fkeys": {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12},
    "numbers": {16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28},
    "nav": {13, 14, 15, 30, 31, 32, 51, 52, 53},
    "modifiers": {0, 29, 37, 50, 58, 70, 75, 88, 94, 95, 96, 100, 101, 102, 103},
    "space": {98},
    "alphas": {
        38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49,
        59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69,
        76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86,
    },
}
