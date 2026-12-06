# GamePower EVA 7 USB HID Protocol (1a2c:2002)

Decoded directly from `DeviceDriver.exe` (v1.0.4.4, `device_type=101`, `kb-k600t`).

## USB Interfaces

| Interface | Usage Page / Usage | Linux `hidraw` | Role |
|---|---|---|---|
| `MI_00` (`input0`) | Generic Desktop / Keyboard | Boot keyboard | Standard keys |
| `MI_01` (`input1`) | Mouse / NKRO / Consumer | Media & NKRO | Extended input |
| `MI_02` (`input2`) | `0xFF00` / `0x01` (64B IN/OUT) | Primary vendor channel | Modes (`0x88`, `0x89`), persistent per-key (`0x8B`), stream init (`0xF0 0xF4`), reset |
| `MI_03` (`input3`) | `0xFF00` / `0x01` (64B IN/OUT) | High-speed streaming channel | Real-time per-key RGB frames (`0xF1`) |

Every Linux `hidraw` write is **65 bytes**: leading `0x00` (unnumbered report ID) followed by a 64-byte zero-padded payload. No checksum byte is used.

## Commands on `MI_02`

### 1. Select Built-in Mode (`0x88`)
```
[0x00, 0x88, 0x00, mode_id, 0x00 * 61]
```
`mode_id`: `1` Always On, `2` Heartbeat, `3` Lightning, `4` No trace on snow, `5` Rotating Storm, `6` Starry dots, `7` Spectrum, `8` Shock wave, `9` Almost triggered, `10` Horse running, `11` Custom (per-key onboard flash).

### 2. Set Mode Parameters (`0x89`)
```
[0x00, 0x89, 0x00, flags, R, G, B, brightness, 0x00 * 57]
```
- `flags = ((colorful & 1) << 7) | ((direction & 3) << 4) | (speed & 0x0F)`
- `R, G, B`: `0..255`
- `brightness`: `0..255`
- `speed`: `0..5`, `direction`: `0..3`

### 3. Write Persistent Per-Key LED Map (`0x8B`, Mode 11)
440-byte buffer (`110 LEDs × 4 bytes`), each LED entry `[R, G, B, 0xFF]` indexed by `led` (`0..106`).
Sent as 8 packets (`chunk = 0..7`):
```
[0x00, 0x8B, length, offset_lo, offset_hi, data[0..59]]
```
- `offset = chunk * 60`
- `length = 0x3C` (60) for `chunk = 0..6`, `0x14` (20) for `chunk = 7`.

### 4. Enter Real-Time Per-Key Streaming Mode (`0xF0 0xF4 0x01`)
```
[0x00, 0xF0, 0xF4, 0x01, 0x00 * 61]
```

### 5. Factory Reset (`0xFF 0xFE 0xAA 0xFF`)
```
[0x00, 0xFF, 0xFE, 0xAA, 0xFF, 0x00 * 60]
```

## Commands on `MI_03`

### Real-Time Per-Key RGB Frame (`0xF1`)
450-byte buffer (`112+ LEDs × 4 bytes`), each LED entry `[R, G, B, gain]` indexed by `led` (`0..106`).
- Official software writes `0x80` (50% brightness) in the 4th byte; writing `0xFF` unlocks full 100% LED brightness.

Sent as 8 packets (`chunk = 0..7`):
```
[0x00, 0xF1, length, offset_lo, offset_hi, data[0..59]]
```
- `offset = chunk * 60`
- `length = 0x3C` (60) for `chunk = 0..6`, `0x1E` (30) for `chunk = 7`.
