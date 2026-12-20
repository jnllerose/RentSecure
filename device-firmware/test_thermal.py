#!/usr/bin/env python3
"""
test_thermal.py — AMG8833 8x8 thermal array sensor test
======================================================

What this proves:
  * The sensor is wired correctly on I2C and answers at its address.
  * It is reading 64 temperature pixels that change when a warm body enters view.

What you learn (features / parameters):
  * Resolution: 8 x 8 = 64 pixels only. Each pixel is a spot temperature in C.
  * Field of view: ~60 deg, so stand 1-2 m away for a clear body heat signature.
  * Pixel decoding: raw 12-bit two's-complement value x 0.25 C.
  * ambient (median of all 64 pixels): the robust "room" reference.
  * hot_delta_c / hot_min_c / hot_min_pixels: the exact rule the real firmware
    uses to decide "a person might be here" (edit in config.py).

Run:
  python3 test_thermal.py
  python3 test_thermal.py --frames 20 --interval 0.25
"""

import argparse
import sys
import time

from config import THERMAL


def _get_bus(bus_num):
    """Return an smbus handle; try smbus2 first, then the older smbus."""
    try:
        import smbus2 as smbus
    except ImportError:
        try:
            import smbus
        except ImportError:
            raise RuntimeError("smbus/smbus2 not installed. Run: sudo apt install python3-smbus")
    return smbus.SMBus(bus_num)


def _decode_12bit(raw):
    """Convert an AMG8833 12-bit two's-complement reading to a signed int."""
    raw &= 0x0FFF           # mask off any upper sign-extension bits
    if raw & 0x0800:        # sign bit (bit 11) set => negative
        raw -= 0x1000
    return raw


def _decode_sign_mag_12bit(raw):
    """Convert an AMG8833 12-bit sign-magnitude thermistor reading to signed int."""
    mag = raw & 0x07FF
    return -mag if (raw & 0x0800) else mag


def read_pixels(bus, addr):
    """Read all 64 pixels. Returns a list of 64 floats (Celsius), row-major."""
    raw_bytes = []
    for base in range(0x80, 0x100, 32):
        raw_bytes.extend(bus.read_i2c_block_data(addr, base, 32))
    pixels = []
    for i in range(0, 128, 2):
        raw = (raw_bytes[i + 1] << 8) | raw_bytes[i]   # little-endian 16-bit
        pixels.append(_decode_12bit(raw) * 0.25)       # 0.25 C per LSB
    return pixels


def read_thermistor(bus, addr):
    """Read the AMG8833's internal reference thermistor (Celsius)."""
    lo = bus.read_byte_data(addr, 0x0E)
    hi = bus.read_byte_data(addr, 0x0F)
    raw = (hi << 8) | lo
    return _decode_sign_mag_12bit(raw) * 0.0625   # thermistor LSB = 0.0625 C


def find_sensor(bus, addresses, errors=None):
    """Probe the known addresses, ensure Normal mode, and return the first that answers."""
    for addr in addresses:
        try:
            # Lightweight 1-byte probe on PCTL register (0x00)
            pctl = bus.read_byte_data(addr, 0x00)
            if pctl != 0x00:
                bus.write_byte_data(addr, 0x00, 0x00)  # wake to Normal mode
                time.sleep(0.05)
            return addr
        except PermissionError:
            raise
        except OSError as e:
            if errors is not None:
                errors[addr] = str(e)
            continue
    return None


def print_grid(pixels, ambient, hot_delta, hot_min):
    """Print an ASCII 8x8 heat map; 'H' marks a hot (person-like) pixel."""
    print("  8x8 thermal grid (top row = sensor top). 'H' = hot pixel")
    print("  " + "-" * 17)
    hot_count = 0
    for row in range(8):
        line = "  |"
        for col in range(8):
            t = pixels[row * 8 + col]
            if t >= ambient + hot_delta and t > hot_min:
                line += "H"
                hot_count += 1
            else:
                line += "."
        print(line + "|")
    print("  " + "-" * 17)
    return hot_count


def main():
    ap = argparse.ArgumentParser(description="AMG8833 thermal sensor test")
    ap.add_argument("--frames", type=int, default=THERMAL["frames"])
    ap.add_argument("--interval", type=float, default=THERMAL["interval"])
    ap.add_argument("--i2c-bus", type=int, default=THERMAL["i2c_bus"])
    args = ap.parse_args()

    try:
        bus = _get_bus(args.i2c_bus)
    except Exception as e:
        sys.exit(
            "Could not open I2C bus %d (/dev/i2c-%d): %s\n"
            "Enable I2C with 'dtparam=i2c_arm=on' in /boot/firmware/config.txt and reboot."
            % (args.i2c_bus, args.i2c_bus, e)
        )
    errors = {}
    try:
        addr = find_sensor(bus, THERMAL["addresses"], errors=errors)
    except PermissionError as e:
        sys.exit("Permission denied opening I2C bus %d: %s\nAdd user to 'i2c' group." % (args.i2c_bus, e))
    if addr is None:
        detail = "; ".join("0x%02X: %s" % (a, msg) for a, msg in errors.items())
        sys.exit(
            "AMG8833 not found on I2C bus %d at 0x68 or 0x69 (%s).\n"
            "Check VIN (5V/3.3V), GND, SDA (pin 3/GPIO2), SCL (pin 5/GPIO3).\n"
            "Also run: sudo i2cdetect -y %d" % (args.i2c_bus, detail or "no response", args.i2c_bus)
        )
    print("AMG8833 found at address 0x%02X" % addr)

    print("\nReading %d frames at %.2fs intervals..." % (args.frames, args.interval))
    print("Tip: wave your hand / stand 1-2 m in front of the sensor and watch for 'H' pixels.")
    try:
        for n in range(args.frames):
            pixels = read_pixels(bus, addr)
            arr = sorted(pixels)
            mid = len(arr) // 2
            ambient = (arr[mid - 1] + arr[mid]) / 2.0  # true median of 64 pixels
            hot = print_grid(pixels, ambient, THERMAL["hot_delta_c"], THERMAL["hot_min_c"])
            print("  frame %2d  min=%5.1fC  max=%5.1fC  median(ambient)=%5.1fC  hot_pixels=%d"
                  % (n + 1, min(pixels), max(pixels), ambient, hot))
            print("  (thermistor ref=%5.1fC)" % read_thermistor(bus, addr))
            time.sleep(args.interval)
    finally:
        bus.close()

    print("\nDone. Interpretation:")
    print("  * Healthy: max clearly ABOVE the ambient median when a warm body is 1-2 m")
    print("    away, with 3+ 'H' pixels clustered together.")
    print("  * All 64 pixels ~0C or identical -> SDA/SCL may be swapped or shorted.")
    print("  * Shows in i2cdetect but every pixel 0 -> the INT wire (see README) may be")
    print("    interfering; leave INT unplugged for this test.")


if __name__ == "__main__":
    main()
