#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Onboarding & Ownership Flows]
]
#v(1em)

== 1. First-time onboarding (renter)

#image("diagrams/onboarding.png", width: 100%)

== 2. Ownership transfer (moving out)

#image("diagrams/ownership-transfer.png", width: 100%)

== 3. Daily use

Home (disarmed) and Away (armed) are toggled from the app. In Away mode,
opening the door triggers verification; the result is either *owner* (no alarm)
or *unknown* (alarm).

== 4. Failure / recovery

#table(
  columns: (2.4fr, 2.6fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Situation*], [*Behavior*],
  [No internet, Wi-Fi associated], [AP stays off; events buffered in SQLite, SMS still works over 4G],
  [No Wi-Fi association], [AP broadcasts + portal (re-provision)],
  [Backend unreachable], [events/media queue locally, flush on reconnect],
  [Device stolen/reset], [identity is local; without the secret it cannot impersonate the device],
)
