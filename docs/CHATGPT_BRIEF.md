# NAVOI GPS EXPORT — loyiha haqida qisqa hisobot (tashqi ko'rib chiqish uchun)

Bu hujjat boshqa AI/mutaxassisga loyihani tushuntirish uchun yozilgan. Unda nima qilingani, nima sinalgani va nima **sinalmagani** halol ko'rsatilgan. Maqsad: ko'rib chiqib, kamchiliklar va yaxshilash g'oyalarini aytish.

## 1. Loyiha nima

Korporativ GPS monitoring va transport parkini boshqarish platformasi (ko'p tashkilotli, ko'p foydalanuvchili). Interfeys: o'zbekcha (asosiy), ruscha va inglizcha. Vaqt zonasi Asia/Tashkent, sana DD.MM.YYYY. Loyiha faqat GPS monitoringga ixtisoslashgan (logistika/ombor modullari ataylab yo'q).

Texnologiyalar:
- **Backend:** Python, FastAPI, SQLAlchemy 2 (async), Pydantic v2, Alembic. Dev/testda SQLite, productionga mo'ljallangan baza PostgreSQL+PostGIS (migratsiya yozilgan, **hech qachon ishga tushirilmagan**). Redis (jonli shina), argon2, JWT (access 15 daq + aylanuvchi refresh, qayta ishlatishni aniqlash), TOTP MFA.
- **Frontend:** React 19 + TypeScript + Vite + Tailwind, TanStack Query, react-hook-form + zod, Leaflet (xarita). Barcha matnlar i18n orqali (uz/ru/en).
- **GPS qabul qilish (gateway):** alohida asyncio TCP serverlar, har protokol uchun adapter.
- **Testlar:** backend pytest (~347 ta), frontend Vitest (~105 ta). Muhim joylarda "mutatsiya" bilan ham tekshirilgan (kod ataylab buzilib, test buni ushlashi tekshirilgan).

## 2. Arxitektura (qisqa)

- `routers/` (API), `services/` (biznes mantiq), `models/`, `schemas/`, `security/`, `gps_gateway/` (TCP serverlar va protokol adapterlari), `workers/` (monitor, hisobot ishchisi), `frontend/src/`.
- **Ko'p tashkilotlilik:** hamma jadvalda `organization_id`; API darajasida filtrlash + PostgreSQL RLS siyosatlari (RLS **sinalmagan**, chunki PostgreSQL ishga tushirilmagan).
- **Rollar:** viewer, dispatcher, manager, org_admin, super_admin; ruxsatlar matritsasi `security/permissions.py`.
- **GPS oqimi:** qurilma → TCP adapter (IMEI bo'yicha autentifikatsiya, validatsiya, takrorni olib tashlash, kechikkan/tartibsiz nuqta belgisi, GPS sakrashini belgilash) → baza → jonli shina (WebSocket) → xarita. Ma'lumot saqlanishidan keyin hodisa mexanizmi ishlaydi (tezlik, geozona, SOS, yoqilg'i va h.k.).
- **Hodisa mexanizmi:** sozlanadigan qoidalar, takrorlanishni bostirish (cooldown), kanallar: veb (ishlaydi), email/Telegram/SMS (kod yozilgan, faqat soxta/mock transport bilan sinalgan; sozlanmagan bo'lsa halol "o'tkazib yuborildi" deb yoziladi).

## 3. Nima qilingan (modullar)

1. **Autentifikatsiya va xavfsizlik:** kirish, MFA (TOTP, sirlari bazada Fernet bilan shifrlangan), parolni tiklash, bloklash (5 xato), kirishga IP bo'yicha tezlik cheklovi (xotirada), xavfsizlik sarlavhalari, audit jurnali.
2. **Super Admin paneli:** tashkilotlarni yaratish/bloklash (bloklangan tashkilotda kirish, tokenlar, sessiyalar va qurilmalar darhol to'xtaydi), global qurilmalar ro'yxati, tizim holati.
3. **Transport, haydovchi, GPS qurilma:** CRUD, arxivlash, biriktirish, diagnostika. Transportga yoqilg'i turi va bak hajmi. Haydovchi ish smenasi. SIM-karta moduli talab qilinmagani uchun olib tashlangan.
4. **GPS protokollar (4 ta adapter):** Teltonika Codec 8/8E, Concox GT06, Queclink (@Track matn), Sinotrack (H02 matn). **Hammasi faqat hujjat namunalari va simulyator bilan sinalgan, haqiqiy qurilmada emas; kodda `verified=False`.**
5. **Jonli xarita:** WebSocket, holat (online/eskirgan/offline), tanlangan transportning yurgan yo'li (tanlangan km gacha, eski qismi so'nib boradi), kartochkada tezlik, yo'nalish, kalit, yoqilg'i.
6. **Safarlar va marshrut tarixi:** safar/to'xtash aniqlash (sozlanadigan qoidalar, Toshkent yarim tunida kunlarga bo'lish), animatsiya, CSV/GPX eksport.
7. **Geozonalar:** doira/ko'pburchak, gisterezis va tasdiqlovchi nuqtalar (GPS xatosidan yolg'on kirish/chiqishni kamaytirish), jadval, kirish/chiqish hodisalari.
8. **Bildirishnomalar:** qoidalar (16 hodisa turi: tezlik, geozona, kalit, offline, uzoq to'xtash, quvvat uzilishi, keskin tormoz/tezlanish, SOS, qurilma nosozligi, smenadan tashqari harakat, yoqilg'i hodisalari), inbox, yetkazish jurnali.
9. **Hisobotlar va analitika:** Excel/PDF (fon ishchisi, navbat, atomik olish), 12 tur, analitika paneli. Fayl matni hozir faqat o'zbekcha.
10. **Yoqilg'i moduli:** datchik manbasi (IO) va bak kalibrovkasi (qadamma-qadam oyna), quyish/kamayish aniqlash (turgan paytda, shovqinga chidamli), sarf (litr, l/100 km), me'yordan ortiq sarfni aniqlash, bildirishnomalar, hisobot, jonli kartochkada manzilgacha taxminiy sarf. Kalibrovka bo'lmasa **litr hisoblanmaydi**, faqat xom qiymat ko'rsatiladi.
11. **Dashboard:** bugungi haqiqiy ko'rsatkichlar, transportlar holati, oxirgi bildirishnomalar, bugungi yoqilg'i.
12. **Interfeys:** ikonkalar, guruhlangan menyu, GPS animatsiyali kirish sahifasi, 3 til.

## 4. Sinov natijalari (haqiqiy raqamlar)

- Avtomatik testlar o'tadi (backend ~347, frontend ~105). Ayrim vaqtga bog'liq testlar kompyuter band bo'lganda ba'zan yiqiladi (flaky), qayta ishga tushirilganda o'tadi.
- **Yuk sinovi (SQLite, bitta jarayon, bitta kompyuter):** 300 qurilma, har 10 soniyada 1 paket: jami ~22 paket/s, serverning tasdiq (ACK) kechikishi o'rtacha ~0.7 s, 95% holatda ~3.8 s gacha, 10 ta paket vaqt tugashi (timeout) berdi. Taxminiy chegara ~25–35 paket/s. Har paketga ~16 ms (shundan hodisa mexanizmi ~10 ms). Optimallashtirish: qoida/geozona keshi, paket logini guruhlab yozish, WAL.
- Simulyator bilan oqim (qurilma → server → xarita → bildirishnoma) brauzerda qo'lda ko'rilgan.

## 5. NIMA SINALMAGAN (muhim)

- **Haqiqiy GPS qurilma bilan hech qanday integratsiya sinalmagan.** Barcha 4 protokol adapteri hujjatga/taxminga asoslangan. Queclink va Sinotrack uchun GPS bloki evristik qidiriladi; alarm baytlari taxminiy.
- **Yoqilg'i datchigi haqiqiy bakda sinalmagan.** Aniqlik datchik sifatiga, o'rnatishga va kalibrovkaga bog'liq. Yoqilg'i chayqalishi, qiya yo'l, harorat ta'siri hisobga olinmagan.
- **PostgreSQL/PostGIS, RLS, partitsiyalash migratsiyasi hech qachon ishga tushirilmagan.** Docker ham sinalmagan (kompyuterda yo'q).
- Email (SMTP), Telegram bot, SMS (Eskiz) haqiqiy hisoblar bilan sinalmagan.
- Katta hajm (minglab transport) va ko'p jarayonli muhit sinalmagan. Tezlik cheklovi xotirada (ko'p jarayonda ishlamaydi).
- Xarita plitkalari bepul OpenStreetMap serveridan (katta yuklamada o'z serveri yoki pullik xizmat kerak).
- Manzilgacha yoqilg'i sarfi to'g'ri chiziq × 1.3 koeffitsient bilan taxminiy; haqiqiy marshrut xizmati (OSRM va h.k.) ulanmagan.
- Interfeys tarjimasi (ru/en) faqat interfeysni qamraydi; Excel/PDF fayllari ichidagi matn o'zbekcha.

## 6. Yozilmagan / keyingi rejalar

- Zaxira nusxa (backup) va tiklash, server resurslari (CPU/RAM) monitoringi, fayl yuklash moduli.
- Ko'p jarayonli tezlik cheklovi (Redis), Docker Compose to'liq sinovi, HTTPS.
- Geozonalar sahifasini soddalashtirish (hozir murakkab maydonlar bor).
- Haqiqiy qurilma bilan qabul sinovi (PHASE 15) va PostgreSQL yuk sinovi (PHASE 14).
- UDP qabul qilish, operator API.

## 7. Ma'lum kamchiliklar va xavflar (o'zim ko'rganlarim)

- Bitta jarayonda SQLite bilan o'tkazish qobiliyati cheklangan; ko'p qurilma uchun PostgreSQL va bir nechta jarayon shart.
- Hodisa mexanizmi har paketda alohida sessiya ochadi (~10 ms), uni birlashtirish mumkin.
- Qoida va geozona keshi 10 soniya: o'zgartirish shuncha kechikib kuchga kiradi.
- Yoqilg'idagi "quyildi/kamaydi" hodisalari faqat transport turganda baholanadi; harakat paytidagi oqish faqat "me'yordan ortiq sarf" orqali bilinadi (oqish/o'g'irlik isboti emas, faqat shubha).
- Demo/simulyator ma'lumotlari haqiqiy GPS ma'lumotidan ajratilgan (alohida skriptlar), lekin bir bazada turishi mumkin.

## 8. ChatGPT'dan nimani so'raymiz

1. **Arxitektura:** 10 000+ transportgacha kengaytirish uchun nima o'zgarishi kerak? (GPS qabul qilishni alohida servisga ajratish, nuqtalarni guruhlab yozish, TimescaleDB/PostGIS partitsiyalash, Redis Streams va h.k.)
2. **GPS protokollar:** haqiqiy qurilma sinovidan oldin qanday xavflar bor? Qaysi qurilma modellarini birinchi navbatda tanlash kerak? Test uchun qanday stend yig'ish mumkin?
3. **Yoqilg'i:** datchik signalini silliqlash, quyish/o'g'irlikni aniqlash algoritmini yaxshilash (chayqalish, qiya yo'l, harorat kompensatsiyasi). Me'yoriy sarfni avtomatik o'rganish (har mashina uchun o'z bazaviy qiymati) g'oyasi.
4. **Xavfsizlik:** korporativ muhit uchun qo'shimcha nimalar kerak (refresh token cookie, CSRF, rate limit Redis, audit append-only, sirlar boshqaruvi)?
5. **UX:** katta ma'lumotli dasturda soddalik va chiroyni qanday saqlash (jadvallar, filtrlar, xarita klasterlash, katta ro'yxatlar)?
6. **Test strategiyasi:** haqiqiy qurilmasiz qabul sinovi, PostgreSQL'da RLS testlari, yuk va chidamlilik (soak) sinovlari.
7. **Prioritet:** yuqoridagi "yozilmagan" ro'yxatdan qaysini birinchi bajarish kerak?

Iltimos javobingizda faraz va aniq faktni ajrating, hujjatda aytilgan sinalmagan joylarni "ishlaydi" deb hisoblamang.
