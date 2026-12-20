# NAVOI GPS EXPORT — AUDIT HISOBOTI (1-bosqich: faqat tahlil, kod o'zgartirilmagan)

Sana: 2026-12-21. Tekshiruv usuli: mavjud kodni o'qish (`grep`/fayl o'qish), migratsiya, konfiguratsiya, Docker fayllari va testlar tuzilmasini ko'rish. Test natijalari avvalgi ishga tushirishlardan (backend 347, frontend 105 test, hammasi SQLite/mock bilan).

**Audit chegaralari (halollik uchun):** barcha fayl qator-qator qayta o'qilmadi. Protokol adapterlarining ichki mantiqi (Teltonika/Concox/Queclink/Sinotrack) bu bosqichda qayta tekshirilmadi, ular haqidagi xulosa mavjud testlarga va avvalgi ishga asoslangan. Quyidagi **[O'QILDI]** belgisi shu audit paytida kod ko'rilganini, **[TAXMIN]** esa kod matnidan kelib chiqqan, lekin ishga tushirib tasdiqlanmagan xulosani bildiradi. PostgreSQL, Redis, Docker, haqiqiy GPS qurilma va tashqi SMS/email bu muhitda yo'q, shuning uchun ularga bog'liq hamma narsa `NOT TESTED`.

## 0. Xulosa

| Daraja | Soni | Asosiylari |
|---|---|---|
| CRITICAL | 4 | RLS gateway/ishchilarni ishdan chiqaradi; zaxira nusxa yo'q; gps_points partitsiyalari va saqlash muddati yo'q; hech narsa haqiqiy qurilma/PostgreSQL'da sinalmagan |
| HIGH | 8 | RLS tranzaksiya chegarasida yo'qoladi; Super Admin RLS ostida bo'sh ko'radi; `.dockerignore` yo'q (sirlar image'ga tushadi); HTTPS/reverse proxy yo'q; proksi orqasida IP noto'g'ri; migratsiya `create_all`; IMEI soxtalashtirish; dashboard GET'da qurish |
| MEDIUM | 11 | |
| LOW | 5 | |

**Umumiy baho:** kod sifati va test qamrovi (SQLite darajasida) yaxshi, lekin loyiha **hali real korxona foydalanishiga tayyor emas**. Asosiy to'siqlar kod uslubida emas, balki **PostgreSQL ostida hech qachon ishga tushirilmaganligi**, RLS dizaynidagi nuqson, zaxira/saqlash/monitoring yo'qligi va haqiqiy qurilma sinovi yo'qligidadir.

## 1. Xavfsizlik topilmalari (alohida)

| # | Daraja | Topilma | Joyi | Tavsiya |
|---|---|---|---|---|
| S1 | **CRITICAL** [O'QILDI + TAXMIN] | RLS siyosati `current_setting('app.current_org', true)` ga tayanadi (`FORCE ROW LEVEL SECURITY`), lekin tenant faqat `current_user` dependency'da o'rnatiladi. GPS gateway, monitor va hisobot ishchilari `set_tenant` ni **hech qachon chaqirmaydi**. PostgreSQL'da sozlama o'rnatilmasa solishtirish NULL beradi: SELECT 0 qator qaytaradi, INSERT `WITH CHECK` da yiqiladi. Ya'ni **GPS qabul qilish va ishchilar PostgreSQL'da umuman ishlamaydi** (taxmin: tasdiqlanmagan, chunki PG yo'q). | `alembic/versions/0001_initial.py:51-54`, `database.py:31-36`, `dependencies.py:44`; chaqiruvchilar: `gps_gateway/ingest.py`, `workers/*`, `services/events.py` | Xizmat roli (`BYPASSRLS`, alohida DB foydalanuvchisi) gateway/ishchilar uchun; API roli `NOBYPASSRLS`. Yoki har xizmatda tenantni aniq o'rnatish. Tasdiqlash: PostgreSQL'da integratsiya testi. |
| S2 | **HIGH** [O'QILDI + TAXMIN] | `set_config(..., true)` tranzaksiya doirasida amal qiladi. `session.commit()` dan keyingi so'rovlar yangi tranzaksiyada **tenantsiz** bajariladi. Aniq misol: `services/dashboard.py:26` `ensure_built` commit qiladi, undan keyingi `Trip`/`Event`/`Notification` hisoblari RLS ostida 0 qaytaradi. Boshqa router'larda ham "commit → so'rov" ketma-ketligi bo'lishi mumkin (hammasi tekshirilmadi). | `database.py:31`, `services/dashboard.py:26-33` | Tenantni har yangi tranzaksiyada qayta o'rnatuvchi SQLAlchemy `after_begin` hodisasi (`session.info["org_id"]` dan). PostgreSQL'da har endpoint uchun test. |
| S3 | **HIGH** [TAXMIN] | `super_admin` uchun `organization_id=None` → tenant `""` → RLS ostida `devices`, `vehicles`, `gps_points` va h.k. bo'sh ko'rinadi. Super Admin paneli hisoblagichlari (`routers/admin.py`) PostgreSQL'da 0 ko'rsatadi. | `routers/admin.py`, `database.py:34-35` | Super Admin so'rovlari uchun alohida siyosat (`current_setting('app.is_super', true) = 'on'`) yoki xizmat roli. |
| S4 | **HIGH** [O'QILDI] | `.dockerignore` yo'q, `Dockerfile` da `COPY . .` (6-qator): `.env`, `dev.db`, `.venv`, `frontend/node_modules`, `reports_data` image'ga tushishi mumkin. Sirlar image qatlamlarida qoladi. | `Dockerfile:6` | `.dockerignore` yozish; sirlarni faqat ish vaqtida (env/secret) berish. Tasdiqlash: `docker build` + `docker history`/fayl tekshiruvi. |
| S5 | **HIGH** [O'QILDI] | HTTPS/reverse proxy yo'q: backend 8000-portda ochiq HTTP, `deploy/` papkasi bo'sh. Parol, token ochiq yuradi. | `docker-compose.yml` (backend `ports: 8000`), `deploy/` | Nginx/Caddy + TLS, `--proxy-headers`, HSTS. |
| S6 | **HIGH** [O'QILDI] | `client_ip()` faqat `request.client.host`. Reverse proxy orqasida barcha foydalanuvchilar bitta IP bo'lib qoladi: kirish tezlik cheklovi hamma uchun bir vaqtda ishlaydi (yoki umuman ma'nosiz), audit/kirish tarixidagi IP noto'g'ri. | `dependencies.py:17-18`, `security/ratelimit.py` | Faqat ishonchli proksidan `X-Forwarded-For` ni olish (`--forwarded-allow-ips`). |
| S7 | **HIGH** [O'QILDI] | GPS qurilma autentifikatsiyasi faqat IMEI. IMEI'ni biladigan kishi soxta pozitsiya yuborishi va haqiqiy qurilma ulanishini siqib chiqarishi mumkin (`old.close()`). Bu Teltonika/Concox protokollarining o'zida mavjud cheklov. | `gps_gateway/server.py:122` | Tarmoq darajasida cheklash (VPN/APN, IP ruxsat ro'yxati), eski ulanish almashtirilganda ogohlantirish va audit, anomaliya (tezlik/sakrash) bayroqlari mavjud, ularni signalga ulash. |
| S8 | MEDIUM [O'QILDI] | Refresh token `sessionStorage`'da (XSS bo'lsa o'g'irlanadi); frontend uchun CSP sarlavhalari yo'q (`netlify.toml` da `headers` yo'q). Backend sarlavhalari (nosniff, X-Frame-Options) bor, lekin statik frontend uchun emas. | `frontend/src/api/client.ts:1,11`, `frontend/netlify.toml` | httpOnly+SameSite cookie'ga o'tish (shunda CSRF himoyasi ham kerak bo'ladi), qat'iy CSP. |
| S9 | MEDIUM [O'QILDI] | Tezlik cheklovi faqat `/auth/login` da va faqat bitta jarayon xotirasida. `/auth/password/forgot`, `/auth/password/reset`, `/auth/mfa/verify` da cheklov yo'q. | `security/ratelimit.py`, `routers/auth.py` | Redis asosidagi umumiy cheklov, MFA urinishlariga alohida limit. |
| S10 | MEDIUM [O'QILDI] | SECRET_KEY o'zgarsa MFA sirini ochish `ValueError` beradi va `login` ichida ushlanmaydi (`services/auth.py:75`): MFA'li foydalanuvchilar uchun **HTTP 500**. Kalit versiyalash/aylantirish mexanizmi yo'q. Tiklash kodlari yo'q, administratorlar uchun MFA majburiy emas. | `security/secrets.py:21-28`, `services/auth.py:75`, `routers/auth.py:61` | Xatoni ushlash (401 + audit), `MultiFernet` bilan kalit aylantirish, recovery kodlar, admin uchun MFA siyosati. |
| S11 | LOW [O'QILDI] | Bloklangan hisob uchun 423 faqat mavjud email'larga qaytadi, bu foydalanuvchi mavjudligini oshkor qiladi. | `services/auth.py:48-51` | Bir xil javob. |
| S12 | LOW | CSRF: hozir token `Authorization` sarlavhasida, shuning uchun amalda talab etilmaydi (N/A). Cookie'ga o'tganda majburiy bo'ladi. | | |
| S13 | LOW [O'QILDI] | Redis uchun parol yo'q (compose ichki tarmog'ida, tashqariga chiqarilmagan). | `docker-compose.yml` | Parol qo'yish. |

## 2. Modullar bo'yicha audit

Daraja: C=CRITICAL, H=HIGH, M=MEDIUM, L=LOW. "Tasdiqlash" ustunida qaysi test holatni isbotlashi ko'rsatilgan.

### 2.1 Backend arxitekturasi va kod sifati — **PASS (SQLite darajasida)**
- Holat: qatlamlar toza (`routers/`, `services/`, `models/`, `schemas/`), ruxsatlar markazlashgan (`security/permissions.py`), 324 ta test funksiyasi / 25 fayl.
- Kamchilik (M): `current_user` har so'rovda 3 ta baza so'rovi (sessiya, foydalanuvchi, tashkilot): `dependencies.py:resolve_user`. Dashboard GET so'rovi yozuvli ish bajaradi (pastda 2.10).
- Kamchilik (M): bog'liqliklar `>=` bilan, qulflangan fayl (lock) yo'q: `requirements.txt` → takrorlanmaydigan build.
- Yechim: bog'liqliklarni qulflash (`pip-tools`/`uv lock`), `current_user` natijasini qisqa keshlash. Tasdiqlash: CI'da toza muhitda build + testlar.

### 2.2 Frontend arxitekturasi va UX — **PASS (mock bilan)**
- Holat: React+TS, i18n (uz/ru/en to'liq kalit testi bilan), ErrorBoundary, xarita, qadamma-qadam yoqilg'i sozlamasi.
- Kamchilik (M): barcha frontend testlari soxta `fetch` va soxta xarita bilan; E2E (Playwright) yo'q; katta ro'yxatlar uchun virtualizatsiya yo'q; jonli xaritada klasterlash bor, lekin 1000+ marker tekshirilmagan.
- Kamchilik (L): Excel/PDF matni faqat o'zbekcha.
- Yechim: Playwright E2E (login, jonli xarita, hisobot yuklash), 2000 markerli render sinovi.

### 2.3 PostgreSQL/PostGIS migratsiyalari — **NOT TESTED** (xavf: **H**)
- Holat: bitta migratsiya `0001_initial.py`, hech qachon ishga tushirilmagan.
- Kamchilik (H): migratsiya `Base.metadata.create_all(...)` (24-qator) ishlatadi, ya'ni sxema migratsiya yozilgan paytdagi **joriy modellardan** olinadi. Keyingi model o'zgarishlari (masalan `fuel_type`, `norm_l_per_100km`, `mfa_secret` uzunligi) uchun versiyalangan migratsiya yo'q; allaqachon yaratilgan bazani yangilab bo'lmaydi.
- Kamchilik (C): `gps_points` faqat `DEFAULT` partitsiyaga ega (42-qator). Oylik/haftalik partitsiyalarni yaratuvchi ish yo'q, ya'ni amalda bitta katta jadval, partitsiyalash foydasiz; saqlash muddati (retention) va eski ma'lumotni o'chirish yo'q.
- Kamchilik (M): `geom geography` STORED ustuni va GiST indeks har yozuvda qimmat (45-qator).
- Yechim: baseline migratsiya + keyingi o'zgarishlar uchun alohida migratsiyalar (aniq DDL), `pg_partman` yoki oddiy rejalashtirilgan partitsiya yaratish, indeksni qayta ko'rib chiqish. Tasdiqlash: toza PostgreSQL'da `alembic upgrade head`/`downgrade`, `alembic check` (modellar bilan farq yo'qligi), partitsiya yaratish testi.

### 2.4 Multi-tenant xavfsizligi va RLS — **FAIL (dizayn nuqsoni) / NOT TESTED** (xavf: **C**)
- API darajasidagi izolyatsiya SQLite testlarida tasdiqlangan: PASS (`tests/test_rbac_tenant.py` va modul testlari).
- RLS: S1–S3 ga qarang. Hozirgi dizayn bilan PostgreSQL'da gateway/ishchilar va Super Admin ishlamaydi.
- Kamchilik (M): `users`, `organizations`, `audit_log`, `roles` RLS ostida emas (faqat ilova filtri).
- Yechim va tasdiqlash: S1–S3 yechimi + PostgreSQL'da testlar: (a) tenant A tenant B qatorini ko'rmaydi/yozmaydi; (b) commit'dan keyin ham izolyatsiya; (c) xizmat roli hammasini ko'radi; (d) super_admin siyosati.

### 2.5 JWT, refresh rotation, MFA, CSRF — **PASS (SQLite) / qisman kamchilik**
- Holat: access 15 daq, aylanuvchi refresh, qayta ishlatishni aniqlash (butun zanjir bekor), 5 xatodan keyin bloklash, TOTP MFA (sirlar shifrlangan), parol kuchi tekshiruvi (argon2).
- Kamchiliklar: S8, S9, S10, S11. HS256 yagona SECRET_KEY bilan (kalit aylantirish yo'q) (M).
- Tasdiqlash: yuqoridagi yechimlar uchun yangi testlar (kalit aylantirish, MFA xatosi 401, forgot/reset limit).

### 2.6 GPS TCP serverlar va protokol adapterlari — **NOT TESTED (haqiqiy qurilmada)** (xavf: **C** ishga tushirish uchun)
- Holat: to'rt adapter, hammasi `verified=False`; simulyator va hujjat namunalari (CRC vektorlari mos kelgan) bilan sinalgan; real TCP soket testlari bor.
- Himoyalar [O'QILDI]: bufer limiti 16 KB (`protocols/base.py:69`), bo'sh turish timeouti 300 s (`server.py:99`), kadr tezligi limiti, noma'lum IMEI uchun IP bloklash.
- Kamchilik (M): global/IP bo'yicha **bir vaqtdagi ulanishlar limiti yo'q**; login qilinmagan ulanish 300 s tinch turishi mumkin (sekin ulanishlar bilan resurs tugatish). `AbuseGuard.failures` lug'ati tozalanmaydi (L).
- Kamchilik (M): UDP yo'q (ayrim qurilmalar UDP ishlatadi).
- Kamchilik (H): S7 (IMEI soxtalashtirish).
- Yechim: ulanish limitlari, login uchun qisqa timeout (masalan 15 s), haqiqiy qurilma qabul sinovi har model/firmware uchun. Tasdiqlash: haqiqiy qurilmadan olingan paket yozuvlari (fixture) + stend sinovi; faqat shundan keyin `verified=True`.

### 2.7 GPS paketlari validatsiyasi va ACK — **PASS (simulyator/pytest)**
- Holat [O'QILDI]: validatsiya (diapazon, vaqt), takror (`device_id, gps_time`), kechikkan/tartibsiz nuqta belgisi, sakrash belgisi, baza xatosida ACK=0 (qurilma qayta yuboradi), poyga holatida IntegrityError'dan keyin alohida yozish.
- Kamchilik (M): takror tekshiruvi oldindan `SELECT ... IN` + keyin INSERT (ikki so'rov); `INSERT ... ON CONFLICT DO NOTHING` samaraliroq.
- Tasdiqlash: PostgreSQL'da parallel bir xil paket testi.

### 2.8 Redis va WebSocket — **NOT TESTED (Redis)** (xavf: **M**)
- Holat [O'QILDI]: token URL'da emas (birinchi xabar), 10 s auth timeout, foydalanuvchiga 5 ulanish limiti, ping, 4401 da qayta ulanish va snapshot. `RedisBus` hech qachon haqiqiy Redis bilan sinalmagan (faqat `MemoryBus` va soxta).
- Kamchilik (M): har WebSocket ulanishi uchun alohida Redis `pubsub` (`services/live.py:67-68`) → ko'p foydalanuvchida ko'p Redis ulanish. Pub/Sub xabarni yo'qotadi (qayta ulanishda snapshot bilan qoplanadi).
- Kamchilik (M): snapshot butun tashkilot transportlarini bir so'rovda oladi (`services/live.py:snapshot`); 10 000 transportda og'ir.
- Yechim: jarayon boshiga bitta obunachi + mahalliy tarqatish, yangilanishni bitta transport uchun sekundiga 1 ga cheklash, snapshotni sahifalash/filtr. Tasdiqlash: Redis bilan integratsiya testi, 500 soxta WebSocket mijoz.

### 2.9 GPS ma'lumotlarini saqlash va performance — **FAIL (10 000 qurilma uchun)** (xavf: **C**/**H**)
- O'lchangan [haqiqiy natija, SQLite, bitta jarayon]: 300 qurilma × 10 s: ~22 paket/s, ACK o'rtacha ~0.7 s, p95 ~3.8 s, 10 ta timeout; profil: paket uchun ~6.5 ms saqlash + ~10 ms hodisa mexanizmi. Taxminiy chegara 25–35 paket/s. **PostgreSQL natijasi yo'q.**
- Kamchilik (H): `raw_packet_log="all"` (config.py:27): har paket uchun qator, saqlash muddati yo'q (jadval cheksiz o'sadi). `gps_points` uchun ham retention yo'q (C, 2.3 ga qarang).
- Kamchilik (H): har paket alohida tranzaksiya (+ alohida hodisa sessiyasi).
- Yechim: 4-bo'limga qarang.

### 2.10 Safar, to'xtash va marshrut hisoblash — **PASS (SQLite)** / kamchilik **H**
- Holat: sof detektor, 24 soat/yarim tunda bo'lish, kunlik qayta qurish keshi; testlar bor.
- Kamchilik (H) [O'QILDI]: `services/dashboard.py:26` har dashboard GET'ida (har ochiq tab uchun 30 s da bir) ≤200 transport uchun `ensure_built` ni chaqiradi: **GET ichida yozuv va og'ir hisob**, RLS bilan ham xato (S2). Bu men yaqinda qo'shgan o'zgarish.
- Yechim: bugungi safar/masofani fon ishchisi hisoblasin, dashboard faqat o'qisin; kamida kesh. Tasdiqlash: 200 transportli parkda dashboard so'rovi vaqti va yozuvsizligi testi.

### 2.11 Geozona va hodisa mexanizmi — **PASS (SQLite)** / kamchiliklar **M**
- Holat: gisterezis va tasdiqlovchi nuqtalar, cooldown, holat `Device.event_state` JSON da; testlar ko'p.
- Kamchilik (M): har paketda har geozona uchun `GeofenceState` ni alohida `get` (`services/events.py:_geofences`), geozona soni ko'paysa O(N) so'rov.
- Kamchilik (M) [TAXMIN, tekshirilmadi]: `run_monitor` har tsiklda tashkilotning barcha qurilmalari bo'yicha aylanadi, yoqilg'i tekshiruvi esa har qurilma uchun 3 soatlik nuqtalarni yuklaydi (`_fuel_checks`): qurilmalar ko'payganda og'ir; ko'p nusxada ishlaganda yagona rahbar (leader) mexanizmi yo'q, takroriy bildirishnoma xavfi.
- Yechim: holatlarni keshlash, monitor uchun `pg_try_advisory_lock`/`SKIP LOCKED`, yoqilg'i tekshiruvini inkremental qilish.

### 2.12 Yoqilg'i algoritmlari — **PASS (sintetik) / NOT TESTED (haqiqiy datchik)** (xavf: **M**)
- Holat: kalibrovka (ekstrapolyatsiyasiz), medianali silliqlash, faqat turgan paytdagi quyish/kamayish, me'yordan ortiq sarf; 200 xil tasodifiy shovqin bilan sinalgan (soxta ijobiy 0).
- Kamchilik: faqat sintetik ma'lumot. Harorat/qiya yo'l kompensatsiyasi yo'q; chiziqsiz bak shakli faqat ko'p nuqtali jadval bilan.
- Tasdiqlash: haqiqiy datchik bilan bakni bosqichma-bosqich to'ldirish va olingan yozuvlarni regressiya fixture qilish.

### 2.13 Hisobotlar va fon ishchilari — **PASS (SQLite)** / **NOT TESTED (Linux/Docker)**
- Holat: atomik navbat olish, qotgan ishni tiklash, path traversal himoyasi (`report_jobs.py` `resolve` tekshiruvi), formula in'ektsiyasi himoyasi, retention 30 kun.
- Kamchilik (M): PDF kirill shrifti Linux'da tekshirilmagan; hisobot ishchisi bitta; ko'p nusxada `claim` atomikligi PostgreSQL'da sinalmagan.
- Tasdiqlash: Docker ichida PDF testi, PostgreSQL'da parallel claim testi.

### 2.14 Audit log — **PASS (ilova darajasida) / NOT TESTED (PG trigger)**
- Holat: `services/audit.record` muhim amallarda chaqiriladi; PostgreSQL'da UPDATE/DELETE taqiqlovchi trigger yozilgan, ishga tushirilmagan.
- Kamchilik (L): faqat yozuvli amallar auditlanadi; ma'lumot o'qish (masalan hisobot yuklash) auditlanmaydi; audit saqlash muddati yo'q.
- Tasdiqlash: PostgreSQL'da `UPDATE audit_log` xatosi testi.

### 2.15 Backup va recovery — **FAIL (mavjud emas)** (xavf: **C**)
- Holat [O'QILDI]: kodda va compose'da zaxira nusxa yo'q (`pg_dump`, WAL arxivi, hisobot hajmi nusxasi topilmadi).
- Yechim: kunlik `pg_dump` + WAL arxivlash (PITR), shifrlangan tashqi saqlash, `reports` hajmi nusxasi, yozma tiklash qo'llanmasi, **muntazam tiklash mashqi**. Tasdiqlash: tozalangan muhitda tiklash va natijaviy qator sonlarini solishtirish (RPO/RTO o'lchash).

### 2.16 Docker, Nginx va HTTPS — **NOT TESTED / qisman FAIL** (xavf: **H**)
- Kamchiliklar [O'QILDI]: S4, S5, S6; compose'da `alembic upgrade` qadami yo'q (bo'sh bazaga ulanadi); backend/gateway/ishchilar uchun `healthcheck` yo'q; resurs limitlari yo'q; frontend servisi/Nginx yo'q; Docker hech qachon ishga tushirilmagan.
- Yechim: migratsiya `job`, healthcheck, Nginx (TLS, proxy headers, WebSocket), `.dockerignore`. Tasdiqlash: `docker compose up` bilan to'liq oqim (login → qurilma → xarita).

### 2.17 Monitoring va logging — **FAIL (mavjud emas)** (xavf: **H**)
- Holat [O'QILDI]: loglash konfiguratsiyasi yo'q (`basicConfig`/JSON log yo'q), metrikalar (Prometheus) yo'q, xatolik kuzatuvi (Sentry) yo'q; `/health/ready` faqat bazani tekshiradi (Redis'ni emas); `/admin/system` faqat baza hisoblagichlari.
- Yechim: strukturali (JSON) loglar, `/metrics` (paket/s, ACK kechikishi, navbat uzunligi, WebSocket soni, baza pool), ogohlantirishlar (qurilma oqimi to'xtashi, baza/Redis uzilishi, disk). Tasdiqlash: metrikalar yuk sinovida o'zgarishi.

### 2.18 Testlar sifati va yetishmayotganlari — **PASS (qamrov) / kamchilik H**
- Kuchli tomonlari: mutatsiya bilan tekshirilgan muhim joylar, real TCP/WebSocket testlari, tenant/RBAC testlari.
- Yetishmaydi: (1) PostgreSQL/RLS/migratsiya testlari; (2) Redis integratsiyasi; (3) E2E; (4) kod qamrovi o'lchovi yo'q; (5) yuk/chidamlilik (soak) CI'da yo'q; (6) protokol "fuzz" testlari; (7) ba'zi vaqtga bog'liq testlar yuk ostida beqaror (kuzatilgan: `routes.test.tsx`, backend'da 2 ta nomaʼlum) (M).
- Yechim: PostgreSQL xizmati bilan CI, `pytest --cov`, beqaror testlarni vaqt-mustaqil qilish.

## 3. 10 000+ GPS qurilma uchun tahlil

**Asos: o'lchangan** ~25–35 paket/s/jarayon (SQLite, hodisalar bilan). PostgreSQL uchun raqam yo'q.

**Talab hisobi (hisob, o'lchov emas):** 10 000 qurilma × 1 paket/10 s = 1 000 paket/s; 1 paket/30 s = 333 paket/s. Bitta qurilma paketida bir necha nuqta bo'lishi mumkin. Kunlik nuqta: 10 s da ~86 mln, 30 s da ~29 mln. Hozirgi jarayon bu yukning ~3 % ini ko'taradi, demak **~30× yaxshilash yoki gorizontal masshtab kerak**.

Har bir taklif mavjud arxitektura (alohida `gps_gateway` jarayoni, Redis pub/sub, FastAPI, ishchilar) bilan solishtirildi:

| Taklif | Zarurmi? | Mavjud arxitekturaga ta'siri | Tavsiya |
|---|---|---|---|
| **Guruhlab yozish (batch)** | **Ha, birinchi** | Hozir har paket alohida tranzaksiya (`ingest._handle`). Navbat + yozuvchi: ko'p paketni bitta tranzaksiyada `INSERT ... ON CONFLICT DO NOTHING`, `devices.last_*` ni har qurilma uchun faqat oxirgisini yangilash. ACK commit'dan keyin (100–200 ms). Kod o'zgarishi o'rtacha, yangi servis kerak emas. | Birinchi bajarish. Kutilgan yutuq: 3–10× (o'lchab tasdiqlash shart). |
| **Hodisa mexanizmini ACK'dan ajratish** | Ha | Hozir ~10 ms/paket ACK yo'lida. Jarayon ichidagi navbat (keyin Streams) orqali orqa fonda ishlatish. Hodisa kechikishi bir necha soniya, qabul etiladi. | Batch bilan birga. |
| **Redis Streams / broker** | Faqat gateway va ishlov berishni **alohida serverlarga** ajratganda | Redis allaqachon bor, Streams (consumer group) qo'shimcha texnologiyasiz. Kafka/RabbitMQ ortiqcha murakkablik. | Keyingi bosqich; 1-bosqichda jarayon ichidagi navbat yetarli. |
| **Alohida GPS ingestion service** | Allaqachon mavjud (`gps_gateway.main`) | Faqat ko'p nusxa va L4 balans (HAProxy/Nginx stream) kerak; holat ulanishga bog'liq, shuning uchun IP/ulanish bo'yicha balans. | Ko'p nusxada ishlashni sinash. |
| **PostgreSQL partitioning** | **Ha, shart** | Hozir faqat DEFAULT partitsiya. Haftalik/oylik partitsiya + retention (eski partitsiyani tashlash) + indekslarni qayta ko'rib chiqish. | Yuqori ustuvorlik. |
| **TimescaleDB** | Hozircha **yo'q** | Qo'shimcha kengaytma, litsenziya/operatsiya murakkabligi. Oddiy partitsiya + BRIN 29–86 mln/kun uchun boshlanishiga yetishi mumkin (o'lchash kerak). Saqlash hajmi/siqish muhim bo'lsa (12+ oy xom ma'lumot) keyin baholash. | Kechiktirish, o'lchovdan keyin qaror. |
| **WebSocket masshtablash** | Ha, o'rta | Jarayon boshiga bitta Redis obunachi, yangilanishni cheklash, snapshotni sahifalash. Sticky session shart emas (holat Redis'da). | Foydalanuvchi soni ko'paysa. |
| **Ko'p worker/ko'p server** | Ha | API (stateless) ko'p nusxa; monitor/hisobot ishchilari uchun rahbar tanlash yoki `SKIP LOCKED`/advisory lock. | Monitor leader-lock bilan. |
| **Connection pooling** | Ha | Hozir SQLAlchemy standart pool (5+10) har jarayonda. PgBouncer (transaction mode) tavsiya; `set_config(..., true)` mos, lekin sessiya darajasidagi narsalar mos emas; asyncpg uchun `statement_cache_size=0`. | PostgreSQL sinovi bilan birga. |

**Tavsiya etilgan masshtab tartibi (keraksiz murakkablik qo'shmasdan):** (1) PostgreSQL + RLS tuzatish + partitsiya, (2) batch yozish + hodisalarni ajratish, (3) o'lchash (yuk sinovi PostgreSQL'da), (4) kerak bo'lsa ko'p gateway nusxa + Streams. Har bosqichda o'lchang, taxmin bilan qaror qilmang.

## 4. Ustuvorlik bo'yicha tuzatish rejasi (keyingi bosqichlar uchun, hali bajarilmagan)

**P0: ishga tushirishdan oldin to'siqlar**
1. Test uchun PostgreSQL muhiti (CI yoki lokal) va baseline migratsiya tekshiruvi.
2. RLS qayta dizayni (S1–S3) + PostgreSQL integratsiya testlari.
3. Migratsiyalarni versiyalash (`create_all` o'rniga aniq DDL) + `alembic check`.
4. `gps_points` partitsiya yaratish va retention; `raw_packets` retention.
5. Backup/restore va tiklash mashqi.
6. `.dockerignore`, migratsiya qadami, healthcheck, Nginx+TLS, proksi sarlavhalari (S4–S6).

**P1: xavfsizlik va barqarorlik**
7. Dashboard GET'dagi yozuvni olib tashlash (2.10).
8. Gateway ulanish limitlari, login timeout, IMEI almashtirish auditi.
9. MFA xatosini 500 emas 401 qilish, kalit aylantirish, recovery kodlar; forgot/reset/MFA limitlari (Redis).
10. Strukturali log + metrikalar + ogohlantirishlar.
11. Refresh token cookie + CSRF + CSP.

**P2: masshtab (o'lchov bilan)**
12. Batch yozish va hodisalarni ajratish; PostgreSQL yuk sinovi; keyin ko'p nusxa/Streams.
13. WebSocket masshtabi, snapshot sahifalash.

**P3:** E2E testlar, kod qamrovi, UDP, hisobot matnlarini tarjima qilish, bog'liqliklarni qulflash.

## 5. Haqiqiy qurilma/PostgreSQL/tashqi hisob kerak bo'lgan, **bajarilgan deb hisoblanmaydigan** tekshiruvlar

- Har bir GPS adapter haqiqiy qurilma bilan (Teltonika, Concox, Queclink, Sinotrack).
- Yoqilg'i datchigi va kalibrovka aniqligi haqiqiy bakda.
- PostgreSQL/PostGIS migratsiya, RLS, partitsiya, audit trigger, parallel yozish.
- Redis Pub/Sub va WebSocket ko'p mijozli.
- Docker Compose to'liq oqimi, HTTPS, PDF shrifti Linux'da.
- Email (SMTP), Telegram, SMS (Eskiz) haqiqiy hisoblar bilan.
- Backup tiklash, yuk va chidamlilik sinovi PostgreSQL'da.

## 6. Keyingi ish tartibi (siz ruxsat bergandan keyin)

Har bosqich: reja → o'zgartirish → test → natijani qayd qilish → regressiya. Birinchi tavsiya etilgan bosqich: **P0-1..3** (PostgreSQL muhiti, RLS dizayni va migratsiyalar), chunki bularsiz keyingi hamma narsa PostgreSQL'da ishlamaydi.


---

## 7. Tuzatishlar qaydi (2-bosqich, kod tomoni) — 2026-12-21

**Muhim:** quyidagi hammasi **kod darajasida yozilgan va PostgreSQL'siz testlar bilan tekshirilgan**. PostgreSQL/Docker/Nginx/haqiqiy qurilmada ishga tushirilmagan, shuning uchun "PASS" faqat SQLite/stub testlarga tegishli. Regressiya: backend 374 test o'tdi.

| Topilma | Nima qilindi | Holat |
|---|---|---|
| S1, S2, S3 (RLS) | `database.py`: `after_begin` hodisasi har yangi tranzaksiyada `app.current_org`/`app.bypass_rls` ni o'rnatadi (commit'dan keyin ham). Xizmat jarayonlari (`gps_gateway`, `workers/*`, embedded gateway) `ServiceSessionLocal` (bypass) ishlatadi; Super Admin API'da bypass; WebSocket snapshot tenantni o'rnatadi. RLS siyosati `bypass OR tenant` ga o'zgardi. | Kod: PASS (stub testlar `tests/test_rls_context.py`). **PostgreSQL'da izolyatsiya: NOT TESTED** |
| 2.3 migratsiya | `0001_initial.py` endi `create_all` ishlatmaydi: qotirilgan `0001_schema.sql` (modellardan hosil qilingan). Test model o'zgarsa yiqiladi (`tests/test_schema_migrations.py`). `organization_id` li har jadval RLS ro'yxatida bo'lishi (yoki ataylab chiqarilishi: `users`, `audit_log`) tekshiriladi. | Kod: PASS. **`alembic upgrade head` PostgreSQL'da: NOT TESTED** |
| 2.3/2.9 partitsiya va saqlash | `services/retention.py` + `workers/maintenance.py`: oylik partitsiyalar oldindan yaratiladi (migratsiya joriy+3 oy), xom paket logi 14 kunda tozalanadi, GPS partitsiyani tashlash ixtiyoriy (`GPS_RETENTION_DAYS`, standart o'chirmaslik). | Sof mantiq va SQLite qismi: PASS (`tests/test_retention.py`). **Partitsiya DDL PostgreSQL'da: NOT TESTED** |
| S4 | `.dockerignore` yozildi (`.env`, `*.db`, `.venv`, testlar va h.k. image'ga tushmaydi). | Fayl yozildi; `docker build` NOT TESTED |
| S5 | `deploy/nginx.conf` (TLS, HSTS, CSP, WebSocket), compose'da backend tashqariga chiqarilmagan, nginx qo'shildi. Netlify uchun ham sarlavhalar. | Yozildi; **NOT TESTED** (Docker yo'q) |
| S6 | `security/netutil.py`: `X-Forwarded-For` faqat `TRUSTED_PROXIES` dan kelganda hisobga olinadi; kirish limiti va audit shu IP'ni ishlatadi. | PASS (`tests/test_admin_security.py`) |
| S9 | `forgot`, `reset`, `mfa/verify` ga IP bo'yicha limit (`SENSITIVE_RATE_LIMIT_PER_MIN`). Limit hali xotirada (bitta jarayon). | PASS (kod); Redis varianti YOZILMAGAN |
| S10 | MFA siri ochilmasa 500 o'rniga 401 (kirish) / 409 (tasdiqlash) + jurnal; `SECRET_KEY_PREVIOUS` bilan kalit aylantirish (`MultiFernet`). Recovery kodlar va admin uchun majburiy MFA **hali yo'q**. | PASS (kod) |
| 2.6 gateway | Ulanishlar limiti (umumiy va IP bo'yicha), login qilinmagan ulanish uchun 30 s timeout, hisoblagichlar to'g'ri bo'shatiladi. Real soket testlari. | PASS (simulyator soketlari). Haqiqiy qurilma NOT TESTED |
| 2.10 dashboard | GET so'rovi endi hech narsa qurmaydi/yozmaydi; bugungi safarlarni `monitor` ishchisi har ~60 s `trips.build_recent` bilan quradi. | PASS (kod). Ko'rsatkichlar ishchi ortidan ~1 daqiqa kechikadi |
| 2.15 backup | `scripts/backup_loop.sh` (pg_dump kunlik, 14 kun), `scripts/restore.sh`, compose'da `backup` servisi, `docs/RUNBOOK.md`. PITR (WAL) va tashqi saqlash **yozilmagan**. | **NOT TESTED** (tiklash mashqi o'tkazilmagan) |
| 2.16 | Compose: `migrate` servisi, healthcheck'lar, Redis paroli, `.env.example`. | **NOT TESTED** |
| 2.17 | `logging_config.py` (JSON loglar, `LOG_FORMAT=json`), `/health/ready` Redis'ni ham tekshiradi. Metrikalar (`/metrics`) va ogohlantirishlar **hali yo'q**. | Kod PASS (import/health testlari); metrikalar YOZILMAGAN |

**Hali ochiq (bu bosqichda tegilmadi):** S7 (IMEI soxtalashtirish: tarmoq darajasida yechiladi), S8 (refresh token cookie va CSRF), batch yozish va hodisalarni ACK'dan ajratish (2.9), WebSocket masshtabi (2.8), monitor leader-lock, `current_user` keshi, geozona holat keshi, E2E testlar, kod qamrovi, bog'liqliklarni qulflash, GiST indeks qayta ko'rib chiqish, UDP.
