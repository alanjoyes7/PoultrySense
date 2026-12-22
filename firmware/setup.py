"""Commission one ESP32-WROOM-32 weighing station from a Windows PC."""

import argparse
import getpass
import math
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def config():
    values = {}
    path = ROOT / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() in ("MODEL_SITE", "DEVICE_TOKEN"):
                values[k.strip()] = v.strip().strip("\"'")
    return values


def origin(site):
    parsed = urlsplit(site)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.netloc != parsed.hostname
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", parsed.hostname)
    ):
        raise ValueError("Use only an HTTPS hostname, without a port, path or login.")
    return "https://" + parsed.hostname


def verified_root(site):
    import certifi

    host = urlsplit(origin(site)).hostname
    ctx = ssl.create_default_context(cafile=certifi.where())
    with (
        socket.create_connection((host, 443), timeout=15) as sock,
        ctx.wrap_socket(sock, server_hostname=host) as conn,
    ):
        if hasattr(conn, "get_verified_chain"):
            der = conn.get_verified_chain()[-1]
        elif hasattr(conn._sslobj, "get_verified_chain"):
            der = ssl.PEM_cert_to_DER_cert(
                conn._sslobj.get_verified_chain()[-1].public_bytes()
            )
        else:
            raise ValueError(
                "Use the project's CPython 3.12 or newer for certificate verification."
            )
    if der not in ctx.get_ca_certs(binary_form=True):
        raise ValueError("Could not verify a trusted root. Check your network.")
    return ssl.DER_cert_to_PEM_cert(der)


def header(site, token, ssid, password, pem):
    if not re.fullmatch(r"[a-zA-Z0-9]{32,256}", token):
        raise ValueError(
            "Check DEVICE_TOKEN in .env. Use the device key configured on your server."
        )
    if not 1 <= len(ssid.encode()) <= 32 or not 8 <= len(password.encode()) <= 63:
        raise ValueError("Use a 1–32 byte Wi-Fi name and an 8–63 byte Wi-Fi password.")
    if not re.fullmatch(
        r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]+-----END CERTIFICATE-----\n?",
        pem,
    ):
        raise ValueError("Invalid root certificate")

    def cstr(value):
        if "\0" in value:
            raise ValueError("Invalid zero byte")
        return '"' + "".join(f"\\{byte:03o}" for byte in value.encode()) + '"'

    return f"""#pragma once
#define GUIDED_STATION 1
#define ENABLE_FEEDER 0
#define ENABLE_GAS 0
#define ENABLE_INTAKE 1
#define OPEN_MS 450
#define UTC_OFFSET 19800
#define STATION_BUILD 0x{secrets.token_hex(4)}u
#define BASE_URL {cstr(origin(site))}
#define DEVICE_TOKEN {cstr(token)}
#define WIFI_NAME {cstr(ssid)}
#define WIFI_PASS {cstr(password)}
#define ROOT_CA {cstr(pem)}
"""


def build(text, port=None):
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        raise ValueError("Windows PowerShell or PowerShell 7 is required")
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    # No personal config, secrets or binaries in the tracked firmware tree.
    with tempfile.TemporaryDirectory(dir=local, prefix="station-") as tmp:
        project = Path(tmp)
        (project / "src").mkdir()
        for f in ("main.cpp", "intake.h", "station_setup.h", "config.example.h"):
            shutil.copy2(HERE / "src" / f, project / "src" / f)
        shutil.copy2(HERE / "platformio.ini", project)
        libs = HERE / ".pio/libdeps/esp32dev"
        if libs.is_dir():
            shutil.copytree(libs, project / ".pio/libdeps/esp32dev")
        (project / "src/farm_config.h").write_text(text, encoding="ascii")
        command = [
            shell,
            "-NoProfile",
            "-File",
            str(HERE / "build.ps1"),
            "-Project",
            str(project),
        ]
        if port:
            command += ["-Upload", "-Port", port]
        print(
            "Building firmware"
            + (f" and uploading on {port}" if port else " with dummy credentials")
            + " ...",
            flush=True,
        )
        proc = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
        )
        if proc.returncode:
            if not port:
                print((proc.stdout + proc.stderr)[-2600:])
            else:
                for line in (proc.stdout + proc.stderr).splitlines():
                    if (
                        any(
                            key in line
                            for key in (
                                "Failed to connect",
                                "Wrong --chip",
                                "Could not open",
                                "Serial port",
                                "A fatal error occurred",
                                "not found",
                            )
                        )
                        and "\\" not in line
                    ):
                        print(line[:200])
            raise ValueError(
                "Build or flash failed. Check the USB driver, port, BOOT button and PlatformIO. Run check for build details."
            )
        print("Upload complete." if port else "Firmware build passed.")


def usb_ports():
    from serial.tools import list_ports

    return [
        p
        for p in list_ports.comports()
        if re.fullmatch(r"COM\d+", p.device, re.IGNORECASE) and p.vid is not None
    ]


def select_port(ports, requested=None):
    if requested:
        if not any(p.device.upper() == requested.upper() for p in ports):
            raise ValueError("Requested USB serial port is unavailable.")
        return requested.upper()
    if len(ports) != 1:
        raise ValueError(
            "Connect one board by USB or specify --port COM5 using the board's actual port."
        )
    return ports[0].device


def station_calibration(empty, loaded, removed, grams):
    if not math.isfinite(grams) or not 10 <= grams <= 5000:
        raise ValueError(
            "Use a known mass between 10 g and 5000 g within your scale capacity."
        )
    if any(
        abs(raw) >= 8388607 or spread < 0 for raw, spread in (empty, loaded, removed)
    ):
        raise ValueError("Check HX711 saturation or wiring.")
    factor = (loaded[0] - empty[0]) * 1000 / grams
    if not 1000 <= abs(factor) < 1e10:
        raise ValueError(
            "No usable scale response. Check the mass, load cell and mounting."
        )
    error = (
        max(empty[1], loaded[1], removed[1], abs(removed[0] - empty[0]))
        * 1000
        / abs(factor)
    )
    if error > 0.5:
        raise ValueError(
            "Tray drift or noise exceeds 0.5 g. Stabilize and repeat calibration."
        )
    return removed[0], factor


class Console:
    def __init__(self, link):
        self.link = link

    def ask(self, command, timeout=12):
        self.link.reset_input_buffer()
        self.link.write(("PS " + command + "\n").encode("ascii"))
        end = time.monotonic() + timeout
        key = "PS " + ("ARMED" if command.startswith("ARM ") else command)
        while time.monotonic() < end:
            msg = self.link.readline().decode("ascii", errors="replace").strip()
            if msg.startswith("PS ERROR"):
                raise ValueError(msg[9:])
            if msg == key or msg.startswith(key + " "):
                return msg[len(key) :].strip()
        raise ValueError(
            "No reply from the station. Check the USB port, firmware and serial monitor."
        )

    def status(self):
        return dict(pair.split("=", 1) for pair in self.ask("STATUS").split())

    def raw(self):
        raw, spread = map(int, self.ask("RAW").split())
        return raw, spread


def commission(station, prompt=input):
    status = station.status()
    if (
        status.get("armed") == "1"
        and prompt(
            "Pause measurements and clear the existing calibration? Type RESET to proceed. "
        )
        != "RESET"
    ):
        raise ValueError("No calibration changes made.")
    station.ask("HOLD")
    if status.get("storage") != "1" or status.get("reader") != "1":
        raise ValueError(
            "Check ESP32 storage and the RC522 reader wiring and 3.3 V supply."
        )
    prompt("Clear the beam and press Enter. ")
    if station.status().get("beam") != "0":
        raise ValueError("Expected a clear beam on GPIO25.")
    prompt("Block the beam, keep it blocked, then press Enter. ")
    if station.status().get("beam") != "1":
        raise ValueError(
            "Expected a blocked beam on GPIO25. Check sensor alignment and polarity."
        )
    prompt("Clear the beam. Hold one loose RFID tag near the reader and press Enter. ")
    tag = station.ask("TAG")
    if tag != station.ask("TAG") or not re.fullmatch(r"(?:[A-F0-9]{2}){4,10}", tag):
        raise ValueError("RFID readings disagree. Test one tag at a time.")
    print("Test tag ID", tag, "— register this exact ID in Flock if it will be used.")
    prompt(
        "Remove the tag. Empty the mounted tray and spill catcher. Wait for stability and press Enter. "
    )
    empty = station.raw()
    mass = float(prompt("Enter your known reference mass in grams, for example 100. "))
    if not math.isfinite(mass) or not 10 <= mass <= 5000:
        raise ValueError(
            "Use a reference between 10 and 5000 g within your scale capacity."
        )
    prompt("Put that reference mass on the tray. Wait for stability and press Enter. ")
    loaded = station.raw()
    prompt("Remove the reference mass, wait for stability and press Enter. ")
    offset, factor = station_calibration(empty, loaded, station.raw(), mass)
    second = float(
        prompt("Enter a second, different check mass in grams, for example 10. ")
    )
    if not math.isfinite(second) or not 2 <= second <= 5000 or second == mass:
        raise ValueError(
            "Use a different known mass of 2 to 5000 g within the scale capacity."
        )
    prompt("Put the check mass on the tray. Wait for stability and press Enter. ")
    actual, spread = station.raw()
    measured = (actual - offset) * 1000 / factor
    print(f"Check mass measured {measured:.2f} g.")
    if abs(measured - second) > 0.5 or spread * 1000 / abs(factor) > 0.5:
        raise ValueError(
            "Check mass failed the 0.5 g tolerance. Recheck mounting and repeat."
        )
    prompt(
        "Remove the check mass and clear the beam. Press Enter to verify server access. "
    )
    status = station.status()
    if status.get("wifi") != "1" or status.get("clock") != "1":
        raise ValueError(
            "Waiting for Wi-Fi or network time. Check 2.4 GHz Wi-Fi and NTP. Re-run calibrate if needed."
        )
    code = station.ask("PROBE", 35)
    if code != "422":
        raise ValueError(
            f"Server check returned {code}. Expected 422 for an empty request. Check DEVICE_TOKEN, site and HTTPS."
        )
    if prompt("Checks passed. Type ARM to start automatic intake reporting. ") != "ARM":
        raise ValueError("Station left paused. Use calibrate to repeat commissioning.")
    station.ask(f"ARM {offset} {factor:.9g}")
    if station.status().get("armed") != "1":
        raise ValueError("Could not confirm activation. Check station status.")
    print(
        "Active. Calibration saved on the ESP32. Register each exact tag ID in the dashboard."
    )


def main():
    import serial

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "action",
        choices=("check", "ports", "install", "calibrate", "status", "monitor", "tags"),
        default="check",
        nargs="?",
    )
    cli.add_argument("--port")
    args = cli.parse_args()
    ports = usb_ports()
    for p in ports:
        print(p.device, p.description)
    if not ports:
        print("No USB serial board detected.")
    if args.action == "ports":
        return
    if args.action == "check":
        build(
            header(
                "https://example.org",
                "d" * 40,
                "setup-example",
                "offline-demo",
                "-----BEGIN CERTIFICATE-----\nYWJj\n-----END CERTIFICATE-----\n",
            )
        )
        print("No upload, no device settings changed.")
        return
    port = select_port(ports, args.port)
    if args.action == "install":
        settings = config()
        site = origin(settings.get("MODEL_SITE", ""))
        token = settings.get("DEVICE_TOKEN", "")
        if not token:
            raise ValueError("Add the matching server DEVICE_TOKEN to .env privately.")
        print(f"Target {port} — original ESP32-WROOM-32 only. HTTPS server {site}")
        if (
            input(
                "This replaces the firmware and requires recalibration. Type FLASH to continue. "
            )
            != "FLASH"
        ):
            print("Cancelled without flashing.")
            return
        import requests

        pem = verified_root(site)
        result = requests.get(site + "/health", timeout=100, allow_redirects=False)
        if result.status_code != 200 or result.json().get("ok") is not True:
            raise ValueError("Server not ready. Check MODEL_SITE and /health.")
        ssid = input("2.4 GHz Wi-Fi name (SSID) ").strip()
        secret = getpass.getpass("Wi-Fi password (hidden) ")
        build(header(site, token, ssid, secret, pem), port)
        time.sleep(2)
    with serial.Serial(port, 115200, timeout=0.35, write_timeout=3) as link:
        time.sleep(3)
        station = Console(link)
        if args.action in ("install", "calibrate"):
            commission(station)
        elif args.action == "status":
            print(station.status())
        elif args.action == "tags":
            if station.status().get("armed") == "1":
                raise ValueError(
                    "Use monitor and the entrance beam for an active unit. Tags mode is only for paused units."
                )
            while (
                input(
                    "Hold one tag and press Enter to scan, or type q to finish. "
                ).lower()
                != "q"
            ):
                print("Tag ID", station.ask("TAG"))
        else:
            print("Monitoring at 115200. Press Ctrl+C to disconnect.")
            while True:
                line = link.readline().decode(errors="replace").strip()
                if line:
                    print(line)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Disconnected.")
    except (ValueError, OSError, EOFError, ImportError) as exc:
        sys.exit(f"Setup stopped. {exc}")
