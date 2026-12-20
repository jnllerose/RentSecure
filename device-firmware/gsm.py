#!/usr/bin/env python3
"""GSM SMS via the SIMCom A7670C (AT commands over UART).

Internet-independent alert channel — used on intrusion / voice SOS when the
backend is unreachable or as an extra escalation path.
"""

import time

from config import GSM


class GSMModule:
    def __init__(self, port=None, baudrate=None):
        self.port = port or GSM["uart_port"]
        self.baudrate = baudrate or GSM["baudrate"]
        self._ser = None

    def _open(self):
        import serial
        if self._ser is None or not self._ser.is_open:
            self._ser = serial.Serial(self.port, self.baudrate, timeout=GSM["timeout"])
        return self._ser

    def _send_at(self, cmd, wait=1.0):
        ser = self._open()
        ser.reset_input_buffer()
        ser.write((cmd + "\r\n").encode())
        time.sleep(wait)
        return ser.read(ser.in_waiting or 1).decode(errors="replace").strip()

    def send_sms(self, number, message, timeout=15.0):
        """Send one SMS. Returns (ok, response)."""
        ser = self._open()
        self._send_at('AT+CMGF=1')          # text mode
        self._send_at('AT+CSCS="GSM"')      # GSM charset
        self._send_at('AT+CMGS="%s"' % number, wait=0.5)
        ser.write((message + "\r\n").encode())
        ser.write(b"\x1a")                  # Ctrl+Z = send
        deadline = time.monotonic() + timeout
        buf = bytearray()
        while time.monotonic() < deadline:
            chunk = ser.read(ser.in_waiting or 1)
            if chunk:
                buf.extend(chunk)
                if b"OK" in buf or b"ERROR" in buf or b"+CMS ERROR" in buf:
                    break
        resp = buf.decode(errors="replace").strip()
        return "ERROR" not in resp, resp

    def send_alert(self, contacts, message):
        """Send a message to a list of phone numbers. Returns [(number, ok), ...]."""
        results = []
        for contact in contacts:
            number = "".join(c for c in contact if c.isdigit())
            if number:
                ok, _resp = self.send_sms(number, message)
                results.append((number, ok))
        return results

    def close(self):
        if self._ser is not None and self._ser.is_open:
            self._ser.close()
            self._ser = None
