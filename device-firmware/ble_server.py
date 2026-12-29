#!/usr/bin/env python3
"""BlueZ D-Bus BLE GATT Server for RentSecure (Raspberry Pi 4B).

Exposes the RentSecure GATT service over BlueZ so the mobile app can pair,
provision Wi-Fi, toggle Home/Away offline, read live Door/Wi-Fi/Thermal status,
start LAN face preview, and perform factory reset / ownership transfer without
requiring an access point or physical button.
"""

import asyncio
import json
import threading

from ble_protocol import (
    CHAR_CONTROL_UUID,
    CHAR_PAIR_UUID,
    CHAR_RESPONSE_UUID,
    CHAR_STATUS_UUID,
    SERVICE_UUID,
    BleCommandHandler,
    ChunkAssembler,
    encode_chunks,
)

try:
    from dbus_next import Variant
    from dbus_next.aio import MessageBus
    from dbus_next.constants import BusType, PropertyAccess
    from dbus_next.service import ServiceInterface, dbus_property, method, signal

    _HAS_DBUS = True
except ImportError:
    _HAS_DBUS = False


if _HAS_DBUS:
    GATT_MANAGER_IFACE = "org.bluez.GattManager1"
    LE_ADV_MANAGER_IFACE = "org.bluez.LEAdvertisingManager1"
    DBUS_OM_IFACE = "org.freedesktop.DBus.ObjectManager"
    GATT_CHRC_IFACE = "org.bluez.GattCharacteristic1"

    class _Advertisement(ServiceInterface):
        def __init__(self, path: str, local_name: str):
            super().__init__("org.bluez.LEAdvertisement1")
            self.path = path
            self.local_name = local_name

        @dbus_property(access=PropertyAccess.READ)
        def Type(self) -> "s":
            return "peripheral"

        @dbus_property(access=PropertyAccess.READ)
        def ServiceUUIDs(self) -> "as":
            return [SERVICE_UUID]

        @dbus_property(access=PropertyAccess.READ)
        def LocalName(self) -> "s":
            return self.local_name

        @dbus_property(access=PropertyAccess.READ)
        def Includes(self) -> "as":
            return ["tx-power"]

        @method()
        def Release(self):
            pass

    class _Application(ServiceInterface):
        def __init__(self):
            super().__init__(DBUS_OM_IFACE)
            self._objs = {}

        def add_object(self, path: str, ifaces: dict):
            self._objs[path] = ifaces

        @method()
        def GetManagedObjects(self) -> "a{oa{sa{sv}}}":
            return self._objs

    class _Service(ServiceInterface):
        def __init__(self, path: str):
            super().__init__("org.bluez.GattService1")
            self.path = path

        @dbus_property(access=PropertyAccess.READ)
        def UUID(self) -> "s":
            return SERVICE_UUID

        @dbus_property(access=PropertyAccess.READ)
        def Primary(self) -> "b":
            return True

    class _Characteristic(ServiceInterface):
        def __init__(self, path: str, uuid: str, flags: list[str], service_path: str):
            super().__init__(GATT_CHRC_IFACE)
            self.path = path
            self.uuid = uuid
            self.flags = flags
            self.service_path = service_path
            self.value = b""
            self.notifying = False

        @dbus_property(access=PropertyAccess.READ)
        def UUID(self) -> "s":
            return self.uuid

        @dbus_property(access=PropertyAccess.READ)
        def Service(self) -> "o":
            return self.service_path

        @dbus_property(access=PropertyAccess.READ)
        def Flags(self) -> "as":
            return self.flags

        @dbus_property(access=PropertyAccess.READ)
        def Value(self) -> "ay":
            return self.value

        @dbus_property(access=PropertyAccess.READ)
        def Notifying(self) -> "b":
            return self.notifying

        @method()
        def ReadValue(self, options: "a{sv}") -> "ay":
            return self.value

        @method()
        def WriteValue(self, value: "ay", options: "a{sv}"):
            self.value = bytes(value)

        @method()
        def StartNotify(self):
            self.notifying = True
            print("[ble] StartNotify", self.uuid)

        @method()
        def StopNotify(self):
            self.notifying = False
            print("[ble] StopNotify", self.uuid)

        def notify_bytes(self, data: bytes):
            self.value = data
            if self.notifying:
                self.emit_properties_changed({"Value": data})

    class _StatusCharacteristic(_Characteristic):
        def __init__(self, path: str, service_path: str, handler: BleCommandHandler):
            super().__init__(path, CHAR_STATUS_UUID, ["read", "notify"], service_path)
            self.handler = handler

        @method()
        def ReadValue(self, options: "a{sv}") -> "ay":
            self.value = json.dumps(self.handler.get_status()).encode("utf-8")
            return self.value

    class _PairCharacteristic(_Characteristic):
        def __init__(self, path: str, service_path: str, handler: BleCommandHandler):
            super().__init__(path, CHAR_PAIR_UUID, ["read"], service_path)
            self.handler = handler

        @method()
        def ReadValue(self, options: "a{sv}") -> "ay":
            self.value = json.dumps(self.handler.get_pair_info()).encode("utf-8")
            return self.value

    class _ControlCharacteristic(_Characteristic):
        def __init__(
            self,
            path: str,
            service_path: str,
            handler: BleCommandHandler,
            response_char: _Characteristic,
            status_char: _StatusCharacteristic,
            loop: asyncio.AbstractEventLoop,
        ):
            super().__init__(
                path, CHAR_CONTROL_UUID, ["write", "write-without-response"], service_path
            )
            self.handler = handler
            self.response_char = response_char
            self.status_char = status_char
            self.assembler = ChunkAssembler()
            self.loop = loop

        @method()
        def WriteValue(self, value: "ay", options: "a{sv}"):
            raw = self.assembler.feed(bytes(value))
            if raw is None:
                return

            def _exec():
                resp = self.handler.handle_packet(raw)
                print(
                    "[ble] cmd=%s ok=%s notifying=%s"
                    % (resp.get("cmd"), resp.get("ok"), self.response_char.notifying)
                )
                payload = json.dumps(resp).encode("utf-8")
                chunks = encode_chunks(payload, max_payload=120)

                async def _send():
                    for chunk in chunks:
                        self.response_char.notify_bytes(chunk)
                        await asyncio.sleep(0.05)
                    st = json.dumps(self.handler.get_status()).encode("utf-8")
                    self.status_char.notify_bytes(st)

                asyncio.run_coroutine_threadsafe(_send(), self.loop)

            threading.Thread(target=_exec, daemon=True).start()


class BleServer:
    """Runs the BlueZ BLE GATT server in a background asyncio thread."""

    def __init__(self, firmware=None, cloud=None, local_server=None):
        self.handler = BleCommandHandler(
            firmware=firmware,
            cloud=cloud,
            local_server=local_server,
        )
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if not _HAS_DBUS:
            print("[ble] dbus-next not installed — BLE GATT server disabled")
            return self
        self._thread = threading.Thread(target=self._run_thread, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def _run_thread(self):
        try:
            asyncio.run(self._serve())
        except Exception as e:
            print("[ble] BLE GATT server stopped:", e)

    async def _find_adapter(self, bus):
        intro = await bus.introspect("org.bluez", "/")
        obj = bus.get_proxy_object("org.bluez", "/", intro)
        om = obj.get_interface("org.freedesktop.DBus.ObjectManager")
        objs = await om.call_get_managed_objects()
        for path, ifaces in objs.items():
            if GATT_MANAGER_IFACE in ifaces and LE_ADV_MANAGER_IFACE in ifaces:
                return path
        return None

    async def _serve(self):
        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        adapter_path = await self._find_adapter(bus)
        if not adapter_path:
            print("[ble] no BlueZ GATT adapter found")
            return

        loop = asyncio.get_running_loop()
        base = "/com/rentsecure/ble"
        svc_path = f"{base}/service0"
        st_path = f"{svc_path}/char0"
        pair_path = f"{svc_path}/char1"
        ctrl_path = f"{svc_path}/char2"
        resp_path = f"{svc_path}/char3"
        adv_path = f"{base}/adv0"

        ident = self.handler._identity()
        local_name = f"RentSecure-{ident['device_id'][:4]}"

        app = _Application()
        svc = _Service(svc_path)
        st_char = _StatusCharacteristic(st_path, svc_path, self.handler)
        pair_char = _PairCharacteristic(pair_path, svc_path, self.handler)
        resp_char = _Characteristic(
            resp_path, CHAR_RESPONSE_UUID, ["read", "notify"], svc_path
        )
        ctrl_char = _ControlCharacteristic(
            ctrl_path, svc_path, self.handler, resp_char, st_char, loop
        )
        adv = _Advertisement(adv_path, local_name)

        bus.export(base, app)
        bus.export(svc_path, svc)
        bus.export(st_path, st_char)
        bus.export(pair_path, pair_char)
        bus.export(ctrl_path, ctrl_char)
        bus.export(resp_path, resp_char)
        bus.export(adv_path, adv)

        app.add_object(svc_path, {"org.bluez.GattService1": {"UUID": Variant("s", SERVICE_UUID), "Primary": Variant("b", True)}})
        for ch in (st_char, pair_char, ctrl_char, resp_char):
            app.add_object(
                ch.path,
                {
                    "org.bluez.GattCharacteristic1": {
                        "UUID": Variant("s", ch.uuid),
                        "Service": Variant("o", svc_path),
                        "Flags": Variant("as", ch.flags),
                    }
                },
            )

        intro = await bus.introspect("org.bluez", adapter_path)
        adapter_obj = bus.get_proxy_object("org.bluez", adapter_path, intro)
        gatt_mgr = adapter_obj.get_interface(GATT_MANAGER_IFACE)
        adv_mgr = adapter_obj.get_interface(LE_ADV_MANAGER_IFACE)
        props = adapter_obj.get_interface("org.freedesktop.DBus.Properties")
        try:
            await props.call_set("org.bluez.Adapter1", "Powered", Variant("b", True))
        except Exception:
            pass

        await gatt_mgr.call_register_application(base, {})
        await adv_mgr.call_register_advertisement(adv_path, {})
        print(f"[ble] advertising '{local_name}' ({SERVICE_UUID})")

        last_status = None
        while not self._stop.is_set():
            try:
                cur = json.dumps(self.handler.get_status()).encode("utf-8")
                if cur != last_status:
                    last_status = cur
                    st_char.notify_bytes(cur)
            except Exception:
                pass
            await asyncio.sleep(2.0)
