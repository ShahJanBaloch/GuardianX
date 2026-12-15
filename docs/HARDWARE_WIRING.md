# GUARDIAN-X Hardware Wiring

## Scope and safety

This document records the pin assignments implemented in `arduino/guardian_x_mega/guardian_x_mega.ino`. No pin assignment was changed during software verification. Physical wiring, electrical measurements, and actuator operation are **NOT TESTED** unless the integration test report states otherwise.

Before connecting a lock or relay load:

- disconnect all power;
- verify the actual Mega board, sensor board voltage, relay module logic, and lock rating;
- use a suitable transistor/MOSFET/relay driver and flyback protection;
- never power a solenoid or lock strike directly from an Arduino GPIO;
- provide a mechanical emergency egress;
- test first with the lock load disconnected and a multimeter/dummy load;
- do not rely on the prototype as the sole life-safety mechanism.

## Exact Mega 2560 pin map

| Device / signal | Mega pin | Firmware behavior |
|---|---:|---|
| LCD RS | 37 | 4-bit parallel LCD |
| LCD E | 38 | Enable |
| LCD D4 | 39 | Data bit 4 |
| LCD D5 | 40 | Data bit 5 |
| LCD D6 | 41 | Data bit 6 |
| LCD D7 | 42 | Data bit 7 |
| R307 TX | RX1 / 19 | `Serial1` receive at 57600 baud |
| R307 RX | TX1 / 18 | `Serial1` transmit at 57600 baud |
| Keypad row 1 | 22 | Matrix row |
| Keypad row 2 | 23 | Matrix row |
| Keypad row 3 | 24 | Matrix row |
| Keypad row 4 | 25 | Matrix row |
| Keypad column 1 | 26 | Matrix column |
| Keypad column 2 | 27 | Matrix column |
| Keypad column 3 | 28 | Matrix column |
| Keypad column 4 | 29 | Matrix column |
| Relay control | 36 | Active-low: HIGH locks, LOW unlocks |
| PIR output | 30 | Rising-edge motion event |
| Reed switch | 31 | `INPUT_PULLUP`; closed = LOW |
| Buzzer | 32 | Active buzzer by default |
| RGB red | 33 | PWM-capable digital output |
| RGB green | 34 | PWM-capable digital output |
| RGB blue | 35 | PWM-capable digital output |
| Status LED | 13 | Onboard LED |

## Power and grounding

- Use the R307 board's documented supply and logic levels. Confirm them on the actual module before wiring.
- All logic devices need a common ground with the Mega.
- The relay coil, buzzer, and lock load require appropriate external driver hardware and supply decoupling.
- Do not use the Mega 5V regulator as a lock-power supply.
- The firmware assumes an **active-low relay**. Confirm the relay module's actual input polarity before applying power.
- The firmware assumes a **common-cathode RGB module** (`RGB_COMMON_ANODE = false`). Change that constant only after identifying the physical module; record the change before testing.

## LCD connection

Wire an HD44780-compatible 16x2 LCD in 4-bit mode:

```text
LCD RS  -> Mega 37
LCD E   -> Mega 38
LCD D4  -> Mega 39
LCD D5  -> Mega 40
LCD D6  -> Mega 41
LCD D7  -> Mega 42
LCD VSS -> GND
LCD VDD -> module-rated supply
LCD RW  -> GND
LCD V0  -> contrast potentiometer
LCD A/K -> backlight supply per module specification
```

The application truncates each line to 16 characters. PIN entry shows only `*`; no PIN digits are printed to the LCD or serial diagnostics.

## R307 connection

```text
R307 TX -> Mega RX1 (19)
R307 RX -> Mega TX1 (18)
R307 GND -> common GND
R307 power -> sensor-rated supply
```

The R307 must not share the USB serial pins used by FastAPI. The Mega USB link is 115200 baud; the R307 `Serial1` link is 57600 baud. Fingerprint templates remain inside the R307.

## Keypad matrix

Rows are Mega 22, 23, 24, 25. Columns are Mega 26, 27, 28, 29. The firmware key map is:

```text
1 2 3 A
4 5 6 B
7 8 9 C
* 0 # D
```

Verify the actual keypad datasheet pin order before connecting. A reversed row/column mapping changes key behavior but must not be corrected by silently changing firmware constants.

## PIR and reed switch

- PIR output connects to Mega 30. Confirm the PIR module's output voltage is Mega-compatible.
- Reed switch connects between Mega 31 and GND. The firmware enables `INPUT_PULLUP`; closed reads LOW and open reads HIGH.
- Confirm the reed's normal state matches the installed door position. The door is treated as closed only when the reed reports closed.
- PIR motion is an informational sensor event. Motion alone is not a criminal or weapon classification.

## Relay and lock output

Mega pin 36 is active-low:

- HIGH at startup, fault, lockout, threat, or shutdown command = locked.
- LOW only during a valid two-factor authorization grant = unlocked.
- The firmware relocks five seconds after unlock.

Use a relay driver or MOSFET module appropriate to the lock. Add flyback suppression across an inductive load. Verify the lock's fail-safe/fail-secure behavior during power loss and emergency egress separately.

## Buzzer and RGB

- Buzzer output: Mega 32.
- RGB channels: red 33, green 34, blue 35.
- Default RGB assumption: common cathode. Confirm the module before use.
- Blue indicates standby/ready; green indicates authorized unlock; red indicates blocked access, lockout, or latched alarm.
- Authentication-failure lockout uses a temporary buzzer alarm. Unauthorized-door alarms remain latched until administrator reset with the door closed.

## Build and upload

1. Install Arduino IDE 2.x and select Arduino Mega 2560 with the correct processor and COM port.
2. Install `Keypad` and `Adafruit Fingerprint Sensor Library`; `LiquidCrystal` is bundled with the AVR core.
3. Open `arduino/guardian_x_mega/guardian_x_mega.ino`.
4. Compile and upload with the relay/lock load disconnected.
5. Close the Arduino Serial Monitor before starting FastAPI.
6. Configure the backend to the same COM port at 115200 baud.

## Manual verification checklist

All items below are required physical tests and are **NOT TESTED** by software-only verification.

1. With lock load disconnected, measure relay input and confirm HIGH/locked at boot.
2. Verify LCD power, contrast, all 16 columns, and masked PIN display.
3. Verify R307 power and `fingerprint_ready:true`; remove the sensor and confirm fail-locked behavior.
4. Verify every keypad key and the `1 2 3 A` / `4 5 6 B` / `7 8 9 C` / `* 0 # D` map.
5. Verify PIR rising edge produces one `MOTION_DETECTED` event.
6. Verify reed open/closed states and unauthorized-door alarm latch.
7. Verify RGB colors and buzzer for standby, valid unlock, authentication lockout, threat, and latched alarm.
8. Enroll a real finger through FastAPI and verify the returned R307 slot matches.
9. Verify known fingerprint + correct PIN unlocks once, then relocks after five seconds.
10. Verify wrong PIN, unknown fingerprint, replay, backend disconnect, and heartbeat timeout never unlock.
11. Verify `UNLOCK_DOOR` alone does nothing.
12. Verify two failed complete attempts cause a ten-second temporary lockout and that the buzzer stops afterward.
13. Verify unauthorized door opening latches the alarm across door close; reset only through authenticated `ALARM_RESET` with the door closed.
14. With a dummy load first, measure relay/lock operation, current, heat, flyback suppression, and fail-safe behavior.

Record measured results, hardware revisions, wiring changes, and any deviations in `docs/INTEGRATION_TEST_REPORT.md`. Do not mark an item passed without performing it.
