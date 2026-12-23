#!/usr/bin/env python3
"""GSM SMS via the SIMCom A7670C (AT commands over UART).

Internet-independent alert channel — used on intrusion / voice SOS with
primary-contact SMS delivery and 30-second multi-contact escalation.
"""

import threading
import time

from config import GSM


def normalize_phone(contact: str) -> str:
    """Keep digits and an optional leading '+' for international format."""
    contact = (contact or "").strip()
    digits = "".join(c for c in contact if c.isdigit())
    if not digits:
        return ""
    return ("+" + digits) if contact.startswith("+") else digits


class GSMModule:
    def __init__(self, port=None, baudrate=None):
        self.port = port or GSM["uart_port"]
        self.baudrate = baudrate or GSM["baudrate"]
        self._ser = None
        self._lock = threading.Lock()

    def _open(self):
        import serial

        if self._ser is None or not self._ser.is_open:
            self._ser = serial.Serial(self.port, self.baudrate, timeout=GSM["timeout"])
        return self._ser

    def _send_at(self, cmd, wait=0.6):
        ser = self._open()
        ser.reset_input_buffer()
        ser.write((cmd + "\r\n").encode())
        time.sleep(wait)
        return ser.read(ser.in_waiting or 1).decode(errors="replace").strip()

    def send_sms(self, number, message, timeout=15.0):
        """Send one SMS. Returns (ok, response)."""
        clean = normalize_phone(number)
        if not clean:
            return False, "invalid phone number"
        with self._lock:
            ser = self._open()
            self._send_at("AT+CMGF=1", wait=0.3)          # text mode
            self._send_at('AT+CSCS="GSM"', wait=0.3)      # GSM charset
            self._send_at('AT+CMGS="%s"' % clean, wait=0.5)
            ser.write((message + "\r\n").encode())
            ser.write(b"\x1a")                            # Ctrl+Z = send
            deadline = time.monotonic() + timeout
            buf = bytearray()
            while time.monotonic() < deadline:
                chunk = ser.read(ser.in_waiting or 1)
                if chunk:
                    buf.extend(chunk)
                    if b"OK" in buf or b"ERROR" in buf or b"+CMS ERROR" in buf:
                        break
                else:
                    time.sleep(0.1)
            resp = buf.decode(errors="replace").strip()
            return ("ERROR" not in resp and "OK" in resp), resp

    def send_alert(self, contacts, message):
        """Send a message to a list of phone numbers. Returns [(number, ok), ...]."""
        results = []
        for contact in contacts:
            number = normalize_phone(contact)
            if number:
                ok, _resp = self.send_sms(number, message)
                results.append((number, ok))
        return results

    def check_reply_ok(self) -> bool:
        """Check unread SMS messages for an 'OK' acknowledgment reply."""
        try:
            with self._lock:
                self._send_at("AT+CMGF=1", wait=0.3)
                resp = self._send_at('AT+CMGL="REC UNREAD"', wait=1.0)
            for line in resp.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("+CMGL:") or stripped in ("OK", "ERROR"):
                    continue
                words = stripped.upper().split()
                if "OK" in words or stripped.upper() in ("OK", "SAFE"):
                    return True
        except Exception:
            pass
        return False

    def close(self):
        with self._lock:
            if self._ser is not None and self._ser.is_open:
                self._ser.close()
                self._ser = None
