# RentSecure — Development Documentation

Companion documents for the manuscript revision, describing the system as it
was upgraded from the original sensor-test prototype.

Each `.typ` file compiles to the matching `.pdf` (generated with Typst).

| # | Document | Contents |
|---|----------|----------|
| 00 | `00-upgrade-list` | Comprehensive list of every upgrade, by component |
| 01 | `01-system-architecture` | Architecture + diagram, responsibilities, stack |
| 02 | `02-data-flow` | Data flow + diagrams (alarm, heartbeat, offline queue, enrollment, Wi-Fi) |
| 03 | `03-database` | Database schema, tables, and ERD |
| 04 | `04-device-firmware` | Firmware state machine, trigger logic, sensors, models |
| 05 | `05-api-reference` | Full REST API endpoint reference |
| 06 | `06-security` | Authentication, rate limits, data protection, privacy |
| 07 | `07-onboarding-flows` | First-time onboarding, ownership transfer, daily use, recovery |

## Diagrams

Diagrams are written in Mermaid (`diagrams/*.mmd`) and rendered to PNG via the
Mermaid CLI (Chromium runs with `--no-sandbox` in `puppeteer-config.json`).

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
