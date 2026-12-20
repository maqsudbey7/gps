# NAVOI GPS EXPORT — ekspluatatsiya yo'riqnomasi (RUNBOOK)

> **Holat:** bu hujjatdagi hamma narsa **yozilgan, lekin haqiqiy serverda/Docker'da/PostgreSQL'da HALI SINALMAGAN (NOT TESTED)**. Birinchi haqiqiy ishga tushirishda har qadamni tekshiring va natijani shu yerga yozing.

## 1. Birinchi ishga tushirish
1. `cp .env.example .env`, parollarni va `SECRET_KEY` ni (>=32 belgi) o'zgartiring. `.env` ni git'ga qo'shmang.
2. Frontend'ni yig'ing: `cd frontend && npm ci && npm run build` (nginx `frontend/dist` ni beradi).
3. TLS sertifikatlarini `deploy/certs/fullchain.pem` va `privkey.pem` ga qo'ying.
4. `docker compose up -d --build`. Tartib: postgres+redis -> `migrate` (alembic upgrade head) -> qolgan servislar -> nginx.
5. Tekshiruv: `docker compose ps` (hammasi healthy), `https://<server>/api/v1/health/ready` -> 200, kirish sahifasi ochiladi.
6. Birinchi Super Admin: hozircha qo'lda yaratiladi (bazaga `super_admin` rolli foydalanuvchi). *TODO: maxsus bootstrap buyrug'i.*

## 2. Zaxira nusxa (backup) va tiklash
- `backup` servisi har 24 soatda `pg_dump -Fc` qiladi (`backups` hajmi, 14 kun saqlanadi). **Bu faqat mantiqiy nusxa: RPO ~ 24 soat.**
- Hisobot fayllari `reports` hajmida; ular qayta yaratilishi mumkin, lekin kerak bo'lsa alohida nusxalang.
- **Tashqi saqlash:** `backups` hajmini boshqa serverga/obyekt saqlashga ko'chiring (bir mashinada qolgan nusxa zaxira emas). *Sozlanmagan.*
- **PITR (WAL arxivlash)** kam ma'lumot yo'qotish uchun kerak; hali sozlanmagan (`archive_command`, `pg_basebackup`).
- **Tiklash:** bo'sh bazada `scripts/restore.sh /backups/<fayl>.dump`. Keyin tekshiring: `SELECT count(*)` asosiy jadvallar bo'yicha (users, vehicles, devices, gps_points) va ilova `health/ready`.
- **Tiklash mashqi** har chorakda o'tkazilsin: RPO/RTO ni o'lchab shu yerga yozing. *Hali o'tkazilmagan.*

## 3. Saqlash muddati va partitsiyalar
- `maintenance` ishchisi 6 soatda bir: kelgusi 3 oylik `gps_points` partitsiyalarini yaratadi, `RAW_PACKET_RETENTION_DAYS` dan eski xom paket logini o'chiradi.
- `GPS_RETENTION_DAYS>0` bo'lsa shu muddatdan eski **butun oylik partitsiya** tashlanadi (qaytarib bo'lmaydi). Standart 0 (o'chirmaslik). Yoqishdan oldin zaxira nusxani tekshiring.
- Ishchi to'xtab qolsa va oy almashsa, yangi oy ma'lumoti DEFAULT partitsiyaga tushadi, keyin o'sha oy partitsiyasini yaratib bo'lmaydi. Ishchi holatini kuzating (log: `maintenance:`).

## 4. Sirlarni aylantirish
- `SECRET_KEY`: yangisini `SECRET_KEY` ga, eskisini `SECRET_KEY_PREVIOUS` ga qo'ying, servislarni qayta ishga tushiring. **Eslatma:** JWT access tokenlar yangi kalit bilan imzolanadi, mavjud sessiyalar bekor bo'ladi (foydalanuvchilar qayta kiradi); MFA sirlari ikkala kalit bilan ochiladi.
- Parollar (`POSTGRES_PASSWORD`, `REDIS_PASSWORD`) o'zgarsa `DATABASE_URL`/`REDIS_URL` ni ham yangilang.

## 5. Ma'lum cheklovlar (kuzating)
- GPS TCP portlari (5027, 5023, 5026, 5013) shifrlanmagan. Tarmoq darajasida cheklang (operator APN/VPN, firewall ruxsat ro'yxati). Qurilma faqat IMEI bilan tasdiqlanadi.
- Metrikalar (`/metrics`), markaziy log yig'ish, ogohlantirishlar yozilmagan: loglar `docker compose logs` orqali.
- Ko'p nusxali `monitor` ishchisi ishlatilmasin (rahbar tanlash yo'q): bitta nusxa.

## 6. PostgreSQL sinovi (hali bajarilmagan)
Kod tomoni yozilgan (`tests/pg/`), lekin yozilgan muhitda PostgreSQL bo'lmagani uchun **birorta ham marta ishga tushirilmagan**. Sizning kompyuteringizda:
1. PostgreSQL 16 (ixtiyoriy: PostGIS bilan) o'rnating yoki Docker'da `postgis/postgis:16-3.4` ni ishga tushiring.
2. PowerShell:
```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:PAROL@localhost:5432/postgres"   # superuser: vaqtinchalik baza va rol yaratadi, tugagach o'chiradi
$env:TEST_REQUIRE_POSTGIS = "0"                                                           # PostGIS bo'lsa "1"
.\.venv\Scripts\python.exe -m pytest tests/pg -v
```
3. Sinaladigan narsalar: `alembic upgrade head`, RLS izolyatsiyasi (egasi bo'lmagan, `NOBYPASSRLS` rol bilan), commit'dan keyin tenant saqlanishi, gateway (xizmat sessiyasi) RLS ostida ishlashi, partitsiya yaratish/yo'naltirish/tashlash, audit trigger.
4. **Kutilayotgan cheklov:** API roli jadval egasi bo'lmagani uchun partitsiya yaratolmaydi (test `test_api_role_cannot_create_partitions...` buni tasdiqlaydi). Shu sababli `maintenance` ishchisiga alohida `MAINTENANCE_DATABASE_URL` (egasi roli) beriladi.
5. Natijani (o'tdi/yiqildi va xato matni) shu hujjatga va `docs/AUDIT_REPORT.md` ga yozing. Testlar PostgreSQL'da birinchi marta ishga tushganda xato berishi mumkin: bu kutilgan, tuzatish kerak bo'ladi.
