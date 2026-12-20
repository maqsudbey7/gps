# NAVOI GPS EXPORT — PHASE 1: Talablar va arxitektura

Holat belgilari: **TASDIQLANGAN** (promptda aniq berilgan) · **TAXMIN** (men taklif qilaman, tasdiq kerak) · **NOMA'LUM** (buyurtmachidan javob kutilmoqda).

---

## 1. Tizim arxitekturasi

Modulli monolit (backend) + mustaqil GPS qabul qilish servisi. Microservice murakkabligi kiritilmaydi.

```
                        Internet
                           |
                  +--------v--------+
                  |  Nginx (HTTPS)  |   80/443
                  +--+-----------+--+
         /api, /ws   |           |  /
              +------v---+   +---v-------+
              | FastAPI  |   | Frontend  |  (React statik build)
              | backend  |   +-----------+
              +--+----+--+
                 |    |  Redis pub/sub (jonli pozitsiya, WS fan-out)
   +-------------+    +-------------+
   |                                |
+--v-----------+              +-----v----------+        +-----------------+
| PostgreSQL + |<-------------+  GPS Gateway   |<-TCP---| GPS qurilmalar  |
| PostGIS      |  batch yozish| (asyncio,      |<-UDP---| (SIM orqali)    |
+--^-----------+              |  mustaqil proc)|        +-----------------+
   |                          +-----------------+  portlar: 5000+ (protokol bo'yicha)
+--+-----------+
| Workers      |  (ARQ/Celery: hisobot, bildirishnoma, safar aniqlash,
| + scheduler  |   geozona, backup, retention)
+--------------+
```

**Asosiy qarorlar**

| Qaror | Sabab |
|---|---|
| GPS Gateway alohida jarayon/konteyner | API ishdan chiqsa ham qurilmalar ma'lumoti yo'qolmaydi; alohida masshtablanadi |
| Gateway → Redis Stream → ingest worker → PostgreSQL | Burst paytida backpressure; paketni avval xom holda saqlash (packet log) |
| Jonli yangilanish: Redis pub/sub → WebSocket | Ko'p backend nusxasida ham ishlaydi |
| Tenant isolation: `organization_id` + PostgreSQL Row-Level Security | Faqat kod darajasiga ishonmaslik |
| GPS nuqtalari: `PARTITION BY RANGE (gps_time)` oylik + PostGIS `geography(Point)` | Katta hajm, retention oson |
| Worker: ARQ (asyncio, Redis) | FastAPI bilan mos, yengil. *(TAXMIN)* |
| Auth: qisqa JWT access (15 daq) + aylantiriladigan refresh (httpOnly cookie), TOTP 2FA | Promptdagi talab |

**Qurilma holati (Online / Stale / Offline)** — sozlanadigan chegaralar, standart *(TAXMIN)*: Online ≤ 5 daq, Stale 5–30 daq, Offline > 30 daq. Qurilmaning yuborish intervaliga moslab tashkilot darajasida o'zgartiriladi.

## 2. ER diagramma

```mermaid
erDiagram
  ORGANIZATION ||--o{ USER : has
  ORGANIZATION ||--o{ VEHICLE : owns
  ORGANIZATION ||--o{ DRIVER : employs
  ORGANIZATION ||--o{ DEVICE : owns
  ORGANIZATION ||--o{ SIM_CARD : owns
  ORGANIZATION ||--o{ GEOFENCE : defines
  ORGANIZATION ||--o{ NOTIFICATION_RULE : configures
  USER }o--|| ROLE : has
  ROLE ||--o{ ROLE_PERMISSION : grants
  PERMISSION ||--o{ ROLE_PERMISSION : in
  USER ||--o{ USER_SESSION : opens
  USER ||--o{ LOGIN_HISTORY : logs
  USER ||--o{ MFA_SECRET : has
  VEHICLE ||--o| DEVICE : "hozirgi biriktirma"
  VEHICLE ||--o{ DEVICE_ASSIGNMENT : history
  DEVICE ||--o{ DEVICE_ASSIGNMENT : history
  DEVICE }o--o| SIM_CARD : uses
  VEHICLE ||--o{ DRIVER_ASSIGNMENT : history
  DRIVER ||--o{ DRIVER_ASSIGNMENT : history
  VEHICLE ||--o{ VEHICLE_DOCUMENT : has
  VEHICLE ||--o{ MAINTENANCE_RECORD : has
  DRIVER ||--o{ DRIVER_DOCUMENT : has
  DEVICE ||--o{ RAW_PACKET : receives
  DEVICE ||--o{ GPS_POINT : produces
  VEHICLE ||--o{ GPS_POINT : "nuqta"
  VEHICLE ||--o{ TRIP : makes
  TRIP ||--o{ STOP : contains
  GEOFENCE ||--o{ GEOFENCE_VEHICLE : applies
  VEHICLE ||--o{ GEOFENCE_VEHICLE : in
  GEOFENCE ||--o{ GEOFENCE_EVENT : emits
  VEHICLE ||--o{ EVENT : triggers
  EVENT ||--o{ NOTIFICATION : creates
  NOTIFICATION ||--o{ NOTIFICATION_DELIVERY : tracks
  VEHICLE ||--o{ FUEL_SENSOR_CALIBRATION : has
  VEHICLE ||--o{ FUEL_EVENT : has
  ORGANIZATION ||--o{ REPORT_JOB : requests
  ORGANIZATION ||--o{ FILE_OBJECT : stores
  ORGANIZATION ||--o{ WEBHOOK : registers
  WEBHOOK ||--o{ WEBHOOK_DELIVERY : logs
  ORGANIZATION ||--o{ API_KEY : issues
  USER ||--o{ AUDIT_LOG : "amal"
```

**Muhim jadvallar**

- `gps_points` (partitioned): `id, org_id, device_id, vehicle_id NULL, gps_time, received_at, geom geography(Point,4326), lat, lon, speed_kmh, heading, altitude, satellites, hdop, ignition NULL, battery NULL, external_voltage NULL, sensors jsonb, event_code NULL, packet_id → raw_packets`. Unikal: `(device_id, gps_time)` — dublikat himoyasi. Indekslar: BRIN(gps_time), B-tree(device_id, gps_time DESC), GiST(geom).
- `raw_packets`: xom baytlar (hex), protokol, decode natijasi (ok/checksum_fail/malformed/dup/late), qurilma, vaqt — nosozlik tahlili uchun, retention qisqa.
- `devices`: `imei UNIQUE`, `protocol`, `model`, `manufacturer`, `firmware`, `config jsonb`, `auth_secret_hash`, `status`, `last_seen_at`, `last_point_id`, `archived_at`.
- `vehicles`, `drivers`, `sim_cards (iccid UNIQUE, phone UNIQUE)`, `*_assignments (valid_from, valid_to)` — tarix saqlanadi.
- `audit_log`: faqat INSERT (DB roli UPDATE/DELETE huquqiga ega emas), `actor, ip, action, entity, before jsonb, after jsonb`.
- Barcha tenant jadvallarida `organization_id NOT NULL` + RLS siyosati.
- O'chirish: yumshoq (`archived_at`); GPS nuqtalarini faqat retention job o'chiradi (arxivga yozgandan keyin).

## 3. Papkalar tuzilishi (backend root'da, `app/` YO'Q)

```
navoi-gps-export/
├── main.py                 # FastAPI app factory, routerlar ulanishi
├── database.py             # engine, session, RLS tenant context
├── config.py               # pydantic-settings (env)
├── dependencies.py         # auth, permission, tenant dependency'lari
├── routers/   auth, users, organizations, vehicles, drivers, devices, sim_cards,
│              live, trips, routes, geofences, notifications, reports, analytics,
│              files, fuel, admin, monitoring, webhooks, audit
├── models/                 # SQLAlchemy modellari (modul bo'yicha)
├── schemas/                # Pydantic
├── services/               # biznes mantiq (trip_detector, geofence_engine, ...)
├── workers/                # ARQ tasklar: reports, notifications, retention, backup
├── security/               # jwt, mfa, rbac, rate_limit, password
├── gps_gateway/
│   ├── server.py           # asyncio TCP/UDP listener
│   ├── pipeline.py         # validate → dedup → order → store → publish
│   └── protocols/          # base.py, teltonika.py, concox.py, queclink.py, sinotrack.py
├── alembic/ + alembic.ini
├── tests/  unit/ integration/ security/ load/ fixtures/packets/
├── frontend/               # React + TS + Vite + Tailwind
│   └── src/ app/ pages/ features/ components/ api/ hooks/ i18n/uz.json
├── deploy/ docker-compose.yml, nginx/, backup/, monitoring/
├── docs/
└── .env.example
```

## 4. API (qisqacha, `/api/v1`)

| Guruh | Endpointlar |
|---|---|
| auth | `POST /auth/login, /refresh, /logout, /password/forgot, /password/reset, /mfa/setup, /mfa/verify`; `GET /auth/sessions`, `DELETE /auth/sessions/{id}` |
| users | CRUD, rol berish, bloklash |
| vehicles / drivers / devices / sim-cards | CRUD + arxivlash; `POST /devices/{id}/assign`, `/unassign`; `GET /devices/{id}/diagnostics`, `/history` |
| live | `GET /live/vehicles` (snapshot), `WS /ws/live` |
| routes / trips | `GET /vehicles/{id}/route?from&to` (sahifalangan/soddalashtirilgan), `GET /trips`, `/trips/{id}`, `/export` |
| geofences | CRUD + `GET /geofences/{id}/events` |
| notifications | `GET`, `POST /{id}/read`, qoidalar CRUD, kanal sozlamalari |
| reports | `POST /reports` (job), `GET /reports/{id}`, `/download` |
| analytics | `GET /analytics/{utilization,drivers,distance,speeding,...}` |
| files | `POST /files` (validatsiya), `GET /files/{id}` |
| admin (super admin) | tashkilotlar, bloklash, tizim holati, audit, backup holati |
| integrations | API kalitlar, webhooklar, `Idempotency-Key` sarlavhasi |
| health | `/health/live`, `/health/ready` |

## 5. Frontend sahifalar xaritasi

Login · MFA · Parolni tiklash · Dashboard · Jonli xarita · Transportlar (+karta) · Haydovchilar · GPS qurilmalar · SIM-kartalar · Marshrut tarixi · Safarlar · Geozonalar · Bildirishnomalar · Yoqilg'i · Hisobotlar · Analitika · Fayllar · Foydalanuvchilar · Sozlamalar · Profil/Sessiyalar · **Super Admin:** Tashkilotlar, Qurilmalar (global), Monitoring, Audit log, Backup, Konfiguratsiya.

## 6. GPS Gateway

- `asyncio` TCP (har ulanish uchun session) va UDP (datagram) serverlari; har protokol o'z portida *(TAXMIN: port ajratish — protokolni aniqlashning eng ishonchli yo'li)*.
- Adapter interfeysi: `identify(buf) → imei`, `decode(buf) → list[Packet]`, `ack(packet) → bytes`, `validate/checksum`.
- Pipeline: paket qabul → xom log → bufer freymlash → checksum → qurilma autentifikatsiyasi (IMEI ro'yxatda bo'lishi shart; noma'lum IMEI rad etiladi va hisoblanadi) → koordinata validatsiyasi (lat/lon diapazon, tezlik chegarasi, sakrash filtri) → dublikat (`device_id+gps_time`) → kechikkan/tartibsiz paket (saqlanadi, lekin "last position"ni orqaga qaytarmaydi) → batch insert → Redis publish → ACK.
- Himoya: ulanish timeouti, maksimal paket hajmi, IP/IMEI bo'yicha rate limit, noto'g'ri paketlar sanagichi va ulanishni uzish.
- **Adapterlar PRODUCTION-READY deb belgilanmaydi**, qurilma modeli va rasmiy protokol hujjati olinmaguncha. Hujjatsiz paket tuzilmasini taxmin qilib yozmayman. Teltonika (Codec 8/8E) va Concox GT06 ochiq hujjatlangan, shuning uchun ularni test vektorlari bilan yozish mumkin, lekin real qurilmada sinalmaguncha "TEKSHIRILMAGAN" holatda qoladi.

## 7. Xavfsizlik arxitekturasi

RBAC (har endpointda `Depends(require_permission(...))`) · RLS · Argon2id · JWT (qisqa muddat, `jti`, revoke ro'yxati Redis'da) · refresh rotation + reuse detection · TOTP 2FA · login urinish limiti va vaqtinchalik bloklash · CSRF (cookie-refresh uchun double-submit) · CSP/HSTS sarlavhalari · rate limiting (Redis) · parametrlangan SQL (ORM) · fayl yuklash: MIME+kengaytma+hajm tekshiruvi, tasodifiy nom, ClamAV (ixtiyoriy konteyner) · sirlar `.env`/Docker secrets · maxfiy maydonlarni shifrlash (SIM/Telegram tokenlari) · audit log append-only · `pip-audit`, `npm audit`, Trivy.

## 8. Deployment rejasi

Docker Compose: `nginx, backend, gps-gateway, worker, scheduler, postgres(postgis), redis, frontend`, `restart: unless-stopped`, healthcheck'lar. Muhitlar: dev / staging / prod (`.env.*`, alohida compose override). Backup: kunlik `pg_dump`/WAL arxivi → shifrlash (age/gpg) → alohida saqlash; **oylik avtomatik restore testi** alohida bazaga. RPO/RTO — buyurtmachi bilan kelishiladi *(NOMA'LUM)*; boshlang'ich taklif: RPO 24 soat (WAL bilan 5 daq), RTO 4 soat.

## 9. Testlash rejasi

pytest (unit/integration/security), `tests/fixtures/packets/` da dekoder test vektorlari (yaroqli, buzilgan, dublikat, kech), tenant isolation testlari (A tashkilot B ma'lumotini ola olmasligi), Vitest (komponentlar), Playwright (login → xarita → hisobot), Locust/k6 (GPS paket oqimi va WS), backup restore testi, haqiqiy qurilma bilan alohida integratsiya sinovi (**faqat qurilma kelgandan keyin**).

## 10. Bosqichlar

Prompt bo'yicha PHASE 1–15. Har bosqich oxirida: kod tekshiruvi → testlar → migratsiya tekshiruvi → API/frontend integratsiya → hujjat. Qabul jadvali (PASS / FAIL / NOT TESTED) `docs/ACCEPTANCE.md` da yuritiladi, hozir barcha band **NOT TESTED**.

---

# 11. Buyurtmachiga savollar (blokirovchi bo'lganlari ★)

**GPS qurilmalar**
1. ★ Marka va aniq model(lar)i? (masalan Teltonika FMB920, Concox GT06N, Queclink GV300, Sinotrack ST-901 …)
2. ★ Protokol hujjati (PDF) yoki ishlab chiqaruvchi nomi va firmware versiyasi?
3. ★ Qurilmalar soni hozir va 1–2 yilda? Nechta tashkilot?
4. Qurilmalar TCP yoki UDP ishlatadi? Yuborish intervali (harakatda / to'xtaganda)?
5. Qurilmada qaysi datchiklar bor: kalit (ignition), tashqi kuchlanish, batareya, yoqilg'i (LLS/analog), SOS tugmasi, CAN, haydovchi identifikatori (iButton/RFID)?
6. Qurilmaga serverdan buyruq yuborish kerakmi (dvigatelni o'chirish, qayta ishga tushirish)? *(xavfsizlik va huquqiy jihatlar bor)*
7. Qurilmada offline bufer (xotira) bormi — aloqa uzilganda keyin yuboradimi?
8. Test uchun 1–2 ta qurilma tez orada beriladimi?

**SIM-kartalar**
9. ★ Operator (Beeline, Ucell, UzMobile, Humans …), tarif turi, **statik/ommaviy IP** bormi? Qurilma serverga ulanishi uchun serverga ommaviy IP kerak.
10. Operatorning korporativ API/portali bormi (balans, trafik)? Bo'lmasa, SIM maydonlari qo'lda kiritiladi.

**Server va infratuzilma**
11. ★ Server qayerda: o'zingizning fizik server, VPS, yoki bulut? Ommaviy statik IP va domen nomi bormi?
12. Server texnik xususiyati (CPU/RAM/disk), OS (Ubuntu?), tarmoq portlarini ochish mumkinmi (TCP/UDP)?
13. Ma'lumotlar rezidentligi: ma'lumotlar O'zbekiston hududida saqlanishi shartmi?
14. Backup uchun alohida saqlash joyi bormi?

**Biznes talablari**
15. Boshlang'ich tashkilotlar va rollar kimlar? Kim Super Admin?
16. GPS tarixini qancha muddat saqlash (6 oy / 1 yil / 3 yil)?
17. Tezlik chegarasi: har transportga alohida yoki umumiy?
18. Safar qoidasi: qancha vaqt to'xtash safarni tugatadi (taklif: 5 daq, tezlik < 3 km/soat)?
19. Bildirishnoma kanallari: Telegram bot (token kerak), SMS provayder (Eskiz/Playmobile? akkaunt kerak), Email (SMTP) — qaysilari kerak va kim API ma'lumotlarini beradi?
20. Yoqilg'i sensori bormi? Bo'lsa turi va kalibrovka jadvali (bakni to'ldirib o'lchash).
21. Xarita tilesi: OpenStreetMap (bepul, yuklama chegarasi) yoki pullik (Yandex/Google/MapTiler)? Yuklama katta bo'lsa o'z tile serveri kerak bo'lishi mumkin.
22. Hisobot shablonlari: buyurtmachining mavjud hisobot namunalari bormi (logotip, shakl)?
23. Maqsad yuklama: bir vaqtda nechta foydalanuvchi, sekundiga nechta GPS paket?
24. Qabul testlari uchun kim mas'ul, muddat qancha?
