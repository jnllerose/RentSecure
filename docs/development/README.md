# RentSecure — Development Documentation

Companion documents for the capstone manuscript revision and technical
reference, updated to reflect the current production build (Heat-first IR
verification, 8 s MP4 clips, GSM auto-sync & escalation, Expo Push, BLE GATT
control, BLE-authenticated LAN face setup, and 5 V 3 A UPS GPIO wiring).

Each `.typ` file compiles to the matching `.pdf` via Typst.

| # | Document | Contents |
|---|----------|----------|
| 00 | `00-upgrade-list` | Comprehensive list of every hardware, firmware, backend, and app upgrade |
| 01 | `01-system-architecture` | Hybrid cloud + BLE/LAN architecture, responsibilities, tech stack |
| 02 | `02-data-flow` | Data flow + diagrams (alarm, heartbeat/door/config, offline queue, face, Wi-Fi) |
| 03 | `03-database` | 8-table schema, Alembic revisions, per-user event history preservation, ERD |
| 04 | `04-device-firmware` | Heat-first fusion, IR CLAHE, face sizing research, Voice SOS, 5 V 3 A UPS GPIO wiring |
| 05 | `05-api-reference` | Full REST, WebSocket, BLE GATT, and local LAN (`:8081`) API reference |
| 06 | `06-security` | JWT, per-device auth, BLE HMAC auth, LAN tokens, media signing, privacy & safety |
| 07 | `07-onboarding-flows` | BLE onboarding, history-preserving ownership transfer, daily use, recovery |
| 08 | `08-user-manual` | End-user manual (hardware LEDs, UPS wiring migration, APK, BLE setup, face, daily use, transfer) |

## Diagrams

Diagrams are written in Mermaid (`diagrams/*.mmd`) and rendered to PNG via the
Mermaid CLI (`puppeteer-config.json` enables `--no-sandbox`):

```bash
cd docs/development/diagrams
for f in *.mmd; do
  npx --yes @mermaid-js/mermaid-cli -i "$f" -o "${f%.mmd}.png" \
    -b white -s 2 -p puppeteer-config.json
done
```

## Regenerate all PDFs

```bash
cd docs/development
for f in 0*.typ; do typst compile "$f" "${f%.typ}.pdf"; done
```
