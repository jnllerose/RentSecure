#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8.5pt)

#align(center)[
  #text(size: 18pt, weight: "bold")[RentSecure — App Run Guide]
]
#align(center)[
  *How to run and test the React Native (Expo) mobile app*
]
#v(1em)

== 1. Prerequisites

+ Node.js 20+ and npm.
+ The RentSecure repository.
+ The backend API running (locally or on the VPS).

== 2. Install

```text
git clone https://github.com/jnllerose/RentSecure.git
cd RentSecure
npm install
```

== 3. Point the app at the backend

The app reads its API URL from `EXPO_PUBLIC_API_URL`. Set it before starting:

```text
export EXPO_PUBLIC_API_URL=http://<backend-host>:8000
```

+ *Local backend:* use `http://localhost:8000`.
+ *VPS backend:* use `http://54.238.209.249:8000` (or your domain).
+ *Physical phone:* use the computer's/VPS IP, not `localhost`.

== 4. Run

```text
npx expo start
```

+ Press `a` to open the Android emulator, or
+ Scan the QR code with the Expo Go app on your phone.

== 5. Test checklist

1. *Register* a new account (name, phone, password) — then *login*.
2. *Sign out* (Settings → Sign Out) and sign back in.
3. *Register a device* — Devices tab → tap *Scan QR Code* and scan the Pi's
   pairing QR (or enter the `device_id` + `secret` manually).
4. *Arm / disarm* — Home tab → toggle *Home* and *Away*.
5. *Add / remove* an emergency contact — Contacts tab.
6. *View events* — Events tab (and optionally add a test event).
7. *Check face status* — Devices tab shows "Face not enrolled" / "Training…" /
   "Face trained".

== 6. What the app does under the hood

+ Authentication uses JWT. After login, the access token is attached as a
  `Authorization: Bearer …` header on every request.
+ All data (contacts, events, settings, mode, devices) is stored on the backend.
+ The device reads the mode from the backend via heartbeat, and the app reads
  the device's face-training status from the backend.

== 7. Notes

+ The token is held in memory only — the app asks you to sign in again after a
  restart.
+ If requests fail, confirm `EXPO_PUBLIC_API_URL` is reachable from the phone
  (same network / correct IP) and the backend `/health` returns `ok`.
