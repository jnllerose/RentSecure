#!/usr/bin/env python3
"""
test_gsm.py — SIMCom A7670C 4G LTE GSM module test (AT commands)
================================================================

What this proves:
  * The module is wired on the UART, powered, has a SIM, and can register to the network.

Pre-requisite (once):
  * Disable the Linux serial console so nothing competes with the module:
        sudo raspi-config nonint do_serial_hw 0
        sudo raspi-config nonint do_serial_cons 1
    then reboot.

Safety note (from the wiring audit):
  * The A7670C silicon uses 1.8V UART. Your carrier board may or may not level-shift.
    Before connecting TX/RX, measure the module TXD idle voltage:
       ~3.3V -> safe direct; ~5V -> add a 1k+2k divider; ~1.8V -> add a level shifter.
  * UART must cross over:
       Pi TX (GPIO14/pin8)  -> Module RXD
       Pi RX (GPIO15/pin10) -> Module TXD

Run:
  python3 test_gsm.py
  python3 test_gsm.py --send-to 09XXXXXXXXX   # optional: send one real test SMS
"""

import argparse
import sys
import time

from config import GSM


def open_serial(port, baud, timeout):
    try:
        import serial
    except ImportError:
        sys.exit("pyserial not installed. Run: pip install pyserial")
    try:
        return serial.Serial(port, baud, timeout=timeout)
    except Exception as e:
        sys.exit("Could not open %s: %s\n"
                 "(Tip: enable UART + disable serial console via raspi-config.)" % (port, e))


def send_at(ser, cmd, wait=1.5, expect=(b"OK", b"ERROR", b">")):
    """Send one AT command and read until an expected token or deadline."""
    ser.reset_input_buffer()
    ser.write((cmd + "\r\n").encode())
    deadline = time.monotonic() + wait
    buf = bytearray()
    while time.monotonic() < deadline:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            buf.extend(chunk)
            if any(tok in buf for tok in expect):
                time.sleep(0.05)
                if ser.in_waiting:
                    buf.extend(ser.read(ser.in_waiting))
                break
    return buf.decode(errors="replace").strip()


def main():
    ap = argparse.ArgumentParser(description="A7670C GSM module test")
    ap.add_argument("--port", default=GSM["uart_port"])
    ap.add_argument("--baud", type=int, default=GSM["baudrate"])
    ap.add_argument("--send-to", default=None, help="phone number to send a test SMS")
    args = ap.parse_args()

    ser = open_serial(args.port, args.baud, GSM["timeout"])
    print("Opened %s @ %d baud. Running AT checks...\n" % (args.port, args.baud))

    checks = [
        ("AT",        "Basic comms",        "expect 'OK'"),
        ("ATI",       "Module identity",    "shows model/firmware (e.g. A7670C...)"),
        ("AT+CPIN?",  "SIM status",         "expect '+CPIN: READY' (not 'SIM PIN' / 'ERROR')"),
        ("AT+CSQ",    "Signal quality",     "first number 0-31; 10+ = usable, 99 = no signal"),
        ("AT+CREG?",  "GSM registration",   "expect '+CREG: 0,1' or '0,5'"),
        ("AT+CEREG?", "LTE registration",   "expect '+CEREG: 0,1' or '0,5'"),
    ]
    for cmd, label, hint in checks:
        resp = send_at(ser, cmd)
        print("[%s] %s" % (cmd, label))
        print("    %s" % (resp or "(no response)"))
        print("    -> %s\n" % hint)

    if args.send_to:
        print("Sending a test SMS to %s ..." % args.send_to)
        r1 = send_at(ser, 'AT+CMGF=1')                  # text mode
        r2 = send_at(ser, 'AT+CSCS="GSM"')              # GSM charset
        if "OK" not in r1 or "OK" not in r2:
            print("  Failed to enter SMS text mode: %r / %r" % (r1, r2))
        else:
            prompt = send_at(ser, 'AT+CMGS="%s"' % args.send_to, wait=3.0, expect=(b">", b"ERROR"))
            if ">" not in prompt:
                print("  Modem did not return '>' prompt: %r" % prompt)
            else:
                ser.write(("RentSecure test SMS\r\n").encode())
                ser.write(b"\x1a")                      # Ctrl+Z = send
                deadline = time.monotonic() + 12.0
                buf = bytearray()
                while time.monotonic() < deadline:
                    chunk = ser.read(ser.in_waiting or 1)
                    if chunk:
                        buf.extend(chunk)
                        if b"OK" in buf or b"ERROR" in buf or b"+CMS ERROR" in buf:
                            break
                print(buf.decode(errors="replace").strip() or "(no response within 12s)")

    ser.close()
    print("\nDone. Interpretation:")
    print("  * 'OK' on AT + READY CPIN + a CSQ value = module + SIM are working.")
    print("  * No response to AT -> check TX/RX crossover and the UART voltage level.")
    print("  * 'AT' echo but no OK -> serial console still active on /dev/serial0.")


if __name__ == "__main__":
    main()
