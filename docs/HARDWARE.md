# PoultrySense · First weighing station

Build one **single-bird test station** before duplicating it. The scale estimates how much feed leaves the tray during one identified visit. A loose RFID tag and two known weights are enough to test the entire bench workflow. Keep the automatic dispenser disconnected.

[Shopping list](#buy-for-one-station) · [Pin map](#wire-with-usb-disconnected) · [Setup](#install-once) · [Acceptance test](#prove-it-works) · [Troubleshooting](#if-something-stops)

[Open the full wiring diagram](station-wiring.svg) · [Load cell and tray assembly](load-cell.svg)

![ESP32 wiring for the RFID reader, scale, break beam and optional DHT22](station-wiring.svg)

This is a signal map. Match printed pin labels on the actual modules. USB powers the board. Each 3V3 label connects to the same 3.3 V rail and each GND label to common ground. Use a breakout or distribution rails if there are not enough physical pins. The drawing assumes a 3.3 V beam pair and an HX711 module with a single 3.3 V supply input. Check each module's current requirement against the board's power budget before connecting it.

## Buy for one station

| Quantity | Part | Check before ordering |
|---|---|---|
| 1 | Original ESP32 DevKitC V4 with ESP32-WROOM-32E module | The project targets PlatformIO `esp32dev`. Choose the original ESP32 family with GPIO16 and GPIO17 exposed. C3, S3, WROVER and ESP32-CAM boards need different arrangements. |
| 1 | USB data cable, computer for first setup, regulated USB supply for operation | A charging-only cable won't flash the board. Use a single power input. |
| 1 | Single-point load cell with four wires and HX711 amplifier | Choose a 3.3 V compatible breakout, preferably 10 samples/s. Size the cell for the entire loaded tray and catcher. Verify small changes on the bench before buying more. |
| 1 | MFRC522 / RC522 SPI reader and loose test cards | Use 13.56 MHz ISO/IEC 14443 A compatible tags. A 125 kHz or 134.2 kHz animal tag won't work with this reader. |
| 1 pair | Infrared break-beam transmitter and receiver | Choose a receiver whose output is LOW when blocked and safe for a 3.3 V GPIO. |
| 2 | Known weights, e.g. 100 g and 10 g | The wizard uses one to calibrate and the other to verify. Also use a separate reference scale for small changes. |
| 1 set | Rigid base, tray, attached spill lip, physical divider, enclosure and strain relief | Only the feed tray and spill catcher should load the scale. Keep bird weight, walls and cables off it. |
| Optional | DHT22 module with 3.3 V data pull-up | Adds temperature and humidity. Individual intake works without it. |

There is no need to buy a motor, gas sensor, dedicated GPU or camera to commission the scale. A phone can run the separate camera interface while its browser is open. A permanent video station requires a powered camera device and a running detection session.

## Wire with USB disconnected

Use the board's **GPIO numbers**. Keep signal levels at 3.3 V, use a shared ground and check the pin names on your particular modules. Do not feed 5 V logic into the ESP32. Keep all wiring dry, enclosed and inaccessible to birds. Follow the [board power and pin guide](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html).

| Component | Connections |
|---|---|
| Load cell → HX711 | Excitation pair to E+ and E−, signal pair to A+ and A−. Use the cell's datasheet to identify wires. Colours vary. Mount the fixed and load ends according to [the load cell guide](https://learn.sparkfun.com/tutorials/load-cell-amplifier-hx711-breakout-hookup-guide). |
| HX711 → ESP32 | DOUT / DT → GPIO16, SCK / CLK → GPIO17. Use the breakout's specified 3.3 V supply and logic connections and GND. |
| [RC522](https://www.nxp.com/docs/en/data-sheet/MFRC522.pdf) → ESP32 | 3.3 V, GND, SDA / SS → GPIO5, SCK → GPIO18, MOSI → GPIO23, MISO → GPIO19, RST → GPIO22. Leave IRQ disconnected. SDA here is SPI chip select. |
| Beam → ESP32 | Receiver OUT → GPIO25. Power both halves per their datasheets. The firmware enables an internal pull-up. Verify that the beam stays blocked for the entire visit. |
| [Optional DHT22](https://learn.adafruit.com/dht/connecting-to-a-dhtxx-sensor) | VCC → 3.3 V, DATA → GPIO27, GND → ground. For a bare sensor use the specified pull-up to 3.3 V. |

![HX711 channel A bridge leads and a side view of the supported tray](load-cell.svg)

**Check the beam before weighing.** Aim the emitter at the receiver across the single entrance. A clear opening should give HIGH on GPIO25 and an interrupted beam should give LOW. Stop if the readings are reversed. The transmitter only needs power. The receiver provides the signal. Verify the exact module's output polarity before purchase. The [ESP32 SPI defaults](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/spi.html) apply to the original ESP32 in this build.

**Check the amplifier.** With separate digital and analogue supply pins, follow the breakout's own pinout and keep digital levels at 3.3 V. Do not assume the single-supply drawing applies. A single-point cell needs clearance under its free end. Both tray and spill catcher must move together.

Test reader distance and orientation with a loose tag. The reader must see that same tag repeatedly at the feeding position. A tag near a leg may be out of range of a reader near the bowl. Confirm appropriate identification and fit with a poultry professional before trying a wearable, especially on quail. Keep ordinary feed and water freely available during trials.

## Install once

On the owner's Windows laptop, open PowerShell in VS Code. The current project already has its Python environment and PlatformIO.

```powershell
Set-Location -LiteralPath 'D:\Mini Project'
.\.edge\Scripts\python -m firmware.setup install
```

1. Connect only the intended board with USB. Close other serial monitors. If several boards are connected, use `ports` below and add `--port COM5` with the correct port. Port discovery cannot verify the board model.
2. Verify the printed COM port and website. Type **FLASH** only if you intend to replace the board firmware and calibrate again. The tool reads `MODEL_SITE` and `DEVICE_TOKEN` from the project's private `.env`. The server must use the same device token. Never substitute the admin password. Leave the HTTPS site address free of paths and trailing credentials.
3. Enter the **2.4 GHz** Wi-Fi name and password in the terminal. Password input is hidden. The tool verifies the HTTPS certificate chain, checks the server's health, builds a temporary configuration and flashes the board. Keep it connected. The hosted server may take time to wake.
4. Follow the prompts to check the clear and blocked beam, then present one loose tag. Record the full uppercase ID including leading zeros. Remove the tag before weighing.
5. With the empty mounted tray and catcher stable, take the empty measurement. Place the first known weight, measure it, then remove it. The wizard computes the signed calibration factor. Verify with the second weight. Changes in the empty reading, noise or a check error above 0.5 g stop activation.
6. Clear the tray and beam. The board checks network time, Wi-Fi, HTTPS and device authorization using an intentionally incomplete request. For this API, HTTP 422 on that probe means the empty payload was rejected after authentication. It creates no measurement. Normal intake submissions must show HTTP 200.
7. Type **ARM** to save calibration on the ESP32. In the dashboard open **Flock** and register the exact UID under **Tag ID** for the intended bird. Use a separate test tag for bench work. Registration must be deliberate so measurements go to the right bird. A printed visual marker is a separate ID.
8. Disconnect from the laptop and power the board by USB. The calibrated station should resume after joining Wi-Fi and getting network time. The laptop can stay off when using the hosted site. No second frontend or Python server needs to run on it.

The temporary build directory is removed on normal exit. The firmware on the board contains Wi-Fi and device credentials. Protect physical access, keep `.local` and `.env` private and rotate credentials if a board is lost. If you interrupt a build, check for leftover `.local/station-*` folders before sharing a project copy. Reinstall if Wi-Fi credentials, server credentials, hostname or the trusted certificate root changes.


## Prove it works

1. First use a dedicated test tag in a **test flock**. Bench measurements are real database writes. Keep a normal ration available separately during any farm trial.
2. Place a known mass on the empty calibrated tray. Keep the beam clear for several seconds. Keep the tag within reader range, interrupt the beam for at least two seconds and remove 10 g without touching the supports. Clear the beam and wait at least three seconds.
3. Check for exactly one `/api/device/intake HTTP 200` line and one visit of roughly 10 g on that bird's profile. The device sends before and after weights. A catcher mounted on the scale holds spilled feed within the weighing system. Food that falls off the assembly will inflate the intake estimate.
4. Repeat with no tag, conflicting tags, a refill, an unstable tray and immediate re-entry. Confirm ambiguous visits are rejected. Check the reader can keep seeing a tag throughout the visit. No collision detector catches every two-bird case, so the physical divider matters.
5. Repeat at least 20 known changes at different tray positions. Record expected grams, measured grams, missed visits, duplicate visits and any wrong tag. Calculate mean absolute error across measured visits. Investigate a wrong assignment or missed small changes before relying on the station.
6. Power-cycle the board. Run `status` and confirm `armed=1`, `reader=1`, `storage=1`, `wifi=1`, `clock=1` and `beam=0` when clear. Repeat one known change. Check the dashboard with the laptop switched off.

The station needs eight stable pre-visit samples over at least 650 ms, two matching tag reads and a visit of at least 500 ms. It waits one second after exit for the tray to settle. It discards differences outside 1–100 g. Small quail visits may fall below the threshold. A missing event means **unknown intake**, never a confirmed zero. The dashboard can support follow-up observation of behaviour and food intake. These measurements alone cannot diagnose disease.

## Commands

Use one command at a time from the project root. Close the monitor with Ctrl+C before opening another serial session.

```powershell
# No hardware required. Compile with dummy credentials. No upload.
.\.edge\Scripts\python -m firmware.setup check

# Find USB serial boards
.\.edge\Scripts\python -m firmware.setup ports

# Example with a manually selected port
.\.edge\Scripts\python -m firmware.setup install --port COM5

# Check an installed station or watch readings
.\.edge\Scripts\python -m firmware.setup status
.\.edge\Scripts\python -m firmware.setup monitor

# Repeat commissioning after changing the tray, moving the assembly or interrupting setup
.\.edge\Scripts\python -m firmware.setup calibrate

# Read more loose tags on a paused unit
.\.edge\Scripts\python -m firmware.setup tags
```

For an already active station, `monitor` prints the UID while a tag is detected during an eligible beam interruption. To identify a new tag, do this with a stable tray and **no weight change**. Enter the exact ID in Flock. The camera's individual ID and the reader UID must be linked to the same profile manually.

For a fresh Windows checkout, follow [the project setup](../GUIDE.md#local-setup), then install the toolchain into the project's Python environment. Network access is needed to fetch board libraries on the first build.

```powershell
.\.edge\Scripts\python -m pip install "platformio==6.2.0" requests certifi
```

## If something stops

| Symptom | What to check |
|---|---|
| No USB port or multiple ports | Use a data cable. Install the appropriate board manufacturer's USB serial driver. Unplug and reconnect to identify the new COM port. Use [PlatformIO's port guidance](https://docs.platformio.org/en/latest/projectconf/sections/env/options/upload/upload_port.html). |
| Upload cannot connect | Close the serial monitor. Check the board model. If your board lacks automatic reset, hold BOOT as upload connects and release it when writing starts. |
| Interrupted or failed calibration | A newly flashed station stays paused. Run `calibrate` again without flashing. Recalibrating an active station requires typing RESET and clears the old tare. |
| `reader=0` or no tag | Check the SPI pins, common ground, 3.3 V supply, antenna distance and 13.56 MHz tag compatibility. |
| `beam=1` while clear | Correct wiring, alignment or output polarity. Use the specified active-low receiver. |
| Scale timeout or drift | Check E+/E− and A+/A− against the load cell's specification. Stabilize the mounting, remove contact with walls and try a known mass again. |
| `wifi=0` or `clock=0` | Check 2.4 GHz credentials, Internet access and network time. A captive portal won't work. |
| HTTP 401, 404 or negative status | 401 indicates a device credential mismatch. An intake 404 can mean an unregistered tag. A negative status suggests a network, time or TLS failure. Check the site's health and reinstall if the certificate root changed. |
| No feed-bin level or empty climate chart | This profile uses the scale for intake. It cannot also measure a storage bin. Temperature and humidity need the optional DHT22. |
| Missing visits after an outage | There is one retry for network or server errors using the same event ID. There is no persistent offline queue. A restart or a visit during a blocking upload may leave gaps. |

**Verification boundary.** The guided firmware was compiled for `esp32dev`. Serial prompts, calibration arithmetic and the API rejection of an empty probe were tested in software. USB flashing, real timing, measurement accuracy, RFID range and automatic restart still need the bench test above.



## From a visit to a health check

![Movement, measured feed removal and confirmed laying feed into an individual baseline for keeper review](screening-flow.svg)

Use the same bird profile for its visual marker and RFID tag. The two identifiers serve different sensors. A camera track without a confirmed identity cannot assign a feeder visit or an egg. The proposed pilot compares recorded changes with independent keeper observations. The station has passed software checks and still needs physical bench testing.
