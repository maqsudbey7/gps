# Qabul jadvali

| Talab | Holat | Izoh |
|---|---|---|
| Model sxemasi (IMEI unikal, dublikat GPS nuqta, NULL maydonlar) | PASS | SQLite'da pytest |
| Qurilma holati Online/Stale/Offline | PASS | unit test |
| Health endpoint /live | PASS | |
| Alembic migratsiya (PostGIS, partition, RLS, audit trigger) | NOT TESTED | PostgreSQL mavjud emas |
| RLS tenant isolation | NOT TESTED | PostgreSQL kerak |
| Docker Compose | NOT TESTED | Docker o'rnatilmagan |
| Login, noto'g'ri parol, 5 xatodan keyin bloklash | PASS | pytest (SQLite) |
| Refresh rotation + reuse detection, logout/revoke | PASS | pytest |
| TOTP 2FA oqimi | PASS | pytest |
| Parolni tiklash (token oqimi) | PASS | email YUBORISH ishlamaydi: SMTP/provayder ulanmagan, dev muhitda logga yoziladi |
| RBAC (endpoint darajasida) va rol matritsasi | PASS | pytest; matritsa TAXMIN, buyurtmachi tasdiqlashi kerak |
| Foydalanuvchilar bo'yicha tenant isolation (API) | PASS | pytest; DB darajasidagi RLS NOT TESTED |
| Rate limiting (IP bo'yicha), CSRF, cookie-refresh | NOT TESTED | hali yozilmagan (PHASE 13) |
| MFA secret shifrlash | NOT TESTED | hali ochiq matnda saqlanadi (PHASE 13) |
| GPS protokol adapterlari | NOT TESTED | qurilma/hujjat kutilmoqda |
| Haqiqiy qurilma integratsiyasi | NOT TESTED | |
| Frontend: login (validatsiya, xato, 2FA maydoni), himoyalangan marshrut, dashboard (yuklanish/xato/bo'sh holat) | PASS | Vitest, 7 test |
| Frontend: build (tsc + vite) | PASS | |
| Login -> dashboard -> sahifani yangilash -> chiqish | PASS | brauzerda qo'lda, SQLite dev bazasi bilan |
| Dashboard: transport/qurilma sonlari bazadan | PASS | pytest (tenant bo'yicha, eskirgan tezlik harakat emas) |
| Dashboard: masofa, safar, qoidabuzarlik, ogohlantirish | NOT TESTED | hisoblanmaydi, "—" ko'rsatiladi (PHASE 9/10) |
| Responsive (mobil sidebar) | NOT TESTED | kod bor, qurilmada ko'rilmagan |
| Playwright E2E | NOT TESTED | yozilmagan |
| Transport CRUD: davlat raqami normallash, VIN/yil/odometr validatsiyasi, dublikat 409 | PASS | pytest |
| Transport: qidiruv, holat filtri, sahifalash, arxiv/tiklash, qurilma biriktirilganda arxivni rad etish | PASS | pytest |
| Transport hujjatlari (sug'urta, ko'rik, pasport) va ta'mirlash tarixi | PASS | pytest + brauzerda qo'lda |
| Haydovchi CRUD, telefon validatsiyasi, arxivlash | PASS | pytest |
| Haydovchi-transport biriktirish tarixi (almashtirish, ajratish, arxivda yopilishi) | PASS | pytest |
| Tashkilotlararo izolyatsiya (transport, haydovchi, hujjat, biriktirish) | PASS | pytest (API darajasi); DB RLS NOT TESTED |
| O'zgarishlar auditga before/after bilan yoziladi | PASS | pytest |
| Frontend: ro'yxat, bo'sh/xato holat, forma validatsiyasi, to'g'ri JSON, 409 xabari, arxiv tasdiqlash, huquqga qarab tugmalar | PASS | Vitest (18 test jami) |
| Brauzer: transport qo'shish, detal sahifa, hujjat qo'shish, muddat belgisi | PASS | qo'lda, SQLite dev bazasi |
| Brauzer: haydovchi sahifasi va biriktirish | NOT TESTED | faqat Vitest bilan sinalgan |
| Haydovchi hujjatlari, fayl yuklash (texnik pasport nusxasi) | NOT TESTED | fayl moduli yozilmagan (PHASE 13/files) |
| Ish smenasi (haydovchi) | NOT TESTED | yozilmagan, buyurtmachi smena qoidalarini aytishi kerak |
| Hujjat muddati bo'yicha bildirishnoma | NOT TESTED | PHASE 10 |
| GPS qurilma CRUD: IMEI (15 raqam, bo'shliqlar olinadi), global unikal, boshqa tashkilot borligi oshkor qilinmaydi | PASS | pytest |
| Qurilma: protokol ro'yxati, konfiguratsiya JSON (10 KB limit), firmware | PASS | pytest |
| Qurilmani transportga biriktirish/ajratish, 1:1 qoidasi, tarix | PASS | pytest + brauzerda qo'lda |
| Qurilma arxivi: transportdan ajratadi, SIM'ni bo'shatadi, IMEI band qoladi, tiklash | PASS | pytest |
| Aloqa holati (online/stale/offline) va filtr | PASS | pytest (last_seen_at qo'lda qo'yilgan; haqiqiy qurilma NOT TESTED) |
| Qurilma diagnostikasi (paket statistikasi, oxirgi paketlar) | PASS | pytest bilan RawPacket yozuvlari; haqiqiy paket oqimi NOT TESTED (PHASE 7) |
| SIM-karta CRUD: telefon/ICCID validatsiyasi va unikalligi, bitta SIM = bitta qurilma, arxiv qoidalari | PASS | pytest |
| Tashkilotlararo izolyatsiya (qurilma, SIM, biriktirish) | PASS | pytest (API darajasi) |
| Frontend: qurilmalar va SIM sahifalari (validatsiya, 409, biriktirish, diagnostika, huquqlar) | PASS | Vitest (27 test jami) |
| Brauzer: qurilma yaratish (SIM bilan), biriktirish, diagnostika oynasi | PASS | qo'lda, SQLite dev bazasi |
| SIM balansi va trafigi | NOT TESTED | OLINMAYDI: operator API ulanmagan, UI buni aytadi |
| IMEI Luhn tekshiruvi | NOT TESTED | ataylab yoqilmagan: ba'zi qurilmalar nostandart ID ishlatadi, buyurtmachi qurilmasi aniqlangach hal qilinadi |
| Qurilmaga buyruq yuborish (qayta ishga tushirish, konfiguratsiyani yuklash) | NOT TESTED | yozilmagan: protokol va ruxsat buyurtmachi bilan kelishiladi |
| Super Admin global qurilma/SIM boshqaruvi | NOT TESTED | PHASE 12 |
| CRC-16/ARC va X-25 standart tekshiruv qiymatlari | PASS | pytest |
| Teltonika Codec 8 hujjat namunasini dekodlash | PASS | pytest (namuna xotiradan tiklangan, CRC mos) |
| Teltonika Codec 8E, manfiy koordinatalar, IO, bo'lingan va birlashgan paketlar | PASS | pytest (paketlar o'zim yig'gan) |
| Teltonika: noto'g'ri CRC, N1≠N2, qisqa/ortiqcha baytlar, noto'g'ri sarlavha, katta paket, Codec 16 | PASS | pytest |
| Concox login namunasi, lokatsiya (yarim sharlar), heartbeat, CRC, resinxronizatsiya | PASS | pytest (lokatsiya paketlari o'zim yig'gan) |
| Dekoderlar tasodifiy axlatda qulamaydi (fuzz, 600 ta kiritish) | PASS | pytest |
| Ingest: validatsiya, dublikat, kech paket, tartibsiz paket, sakrash belgisi, tenant/vehicle bog'lash | PASS | pytest |
| Ingest: baza ishlamasa ACK=0, publish ishlamasa saqlash davom etadi | PASS | pytest |
| Haqiqiy TCP: login, ACK, dublikat, noto'g'ri CRC, noma'lum IMEI, bloklash, timeout, qayta ulanish, tezlik limiti | PASS | pytest (real socket, SQLite) |
| Muhim himoyalar mutatsiya bilan tekshirildi (CRC, kech paket) | PASS | qo'lda |
| Teltonika/Concox adapterlari HAQIQIY QURILMADA | NOT TESTED | qurilma yo'q; `verified=False` |
| Concox: ACC, batareya, alarm, lokatsiyaga javob talabi | NOT TESTED | hujjat yo'q, dekodlanmaydi |
| Queclink, Sinotrack, Teltonika Codec 16, UDP | NOT TESTED | YOZILMAGAN (hujjat yo'q) |
| Redis publish (haqiqiy Redis) | NOT TESTED | Redis yo'q; faqat soxta publisher bilan |
| PostgreSQL'da partitioned gps_points ga yozish | NOT TESTED | PostgreSQL yo'q |
| Yuklama: ko'p ming qurilma, paket tezligi | NOT TESTED | PHASE 14 |
| gps-gateway Docker servisi | NOT TESTED | Docker yo'q |
| Jonli snapshot (`GET /live/vehicles`): holatlar, harakat, haydovchi, tashkilot izolyatsiyasi, filtrlar | PASS | pytest |
| "Online" faqat aloqa VA koordinata yangi bo'lsa; eskirgan tezlik harakat emas; soat siljishi (<5 daq) bardoshli | PASS | pytest + Vitest |
| WebSocket `/ws/live`: birinchi xabarda auth (token URL'da emas), noto'g'ri token/xabar/katta xabar rad etiladi | PASS | pytest (real uvicorn + real WS klient) |
| WebSocket: faqat o'z tashkilotining yangilanishlari, vehicle'siz qurilma yuborilmaydi | PASS | pytest (mutatsiya bilan tekshirildi) |
| WebSocket: logout / bloklash / rol o'zgarishi / token muddati tugashida ulanish yopiladi (4401), ping, ulanish limiti (5) | PASS | pytest (mutatsiya bilan tekshirildi) |
| Qurilma paketi -> ingest -> WebSocket -> klient (uchdan-uchga) | PASS | pytest |
| Frontend: ro'yxat, filtr, qidiruv, tafsilot, kuzatish, position yangilash, eski/takror xabarni tashlash, qayta ulanish (4401 refresh), 4403 | PASS | Vitest (14 test; xarita komponenti soxtalashtirilgan) |
| Brauzerda: Leaflet xarita, klaster, marker harakati, tanlash, tafsilot | PASS | qo'lda: simulyator -> gateway -> API -> brauzer (SQLite, xotira shinasi) |
| Teltonika SIMULYATORI bilan oqim | PASS | simulyator haqiqiy qurilma EMAS; adapterni tasdiqlamaydi |
| Redis shinasi (RedisBus) haqiqiy Redis bilan | NOT TESTED | Redis yo'q; kod yozilgan, faqat MemoryBus sinalgan |
| Ko'p WebSocket ulanishi / yuklama | NOT TESTED | PHASE 14 |
| Mobil ko'rinishda xarita | NOT TESTED | qurilmada ko'rilmagan |
| Marshrutlar va geozonalarni xaritada ko'rsatish | NOT TESTED | YOZILMAGAN: PHASE 9 (marshrut) va PHASE 10 (geozona) |
| Xarita tile'lari (OpenStreetMap) | NOT TESTED | ochiq OSM serveri ishlayapti, lekin production yuklamasi uchun buyurtmachi qarori (o'z tile serveri/pullik) kerak |
| Token WebSocket orqali (cookie emas) | KNOWN LIMIT | access token JS xotirasida; XSS himoyasi PHASE 13 |
| Safar aniqlash algoritmi: bitta/ikki safar, qisqa to'xtash, chegara, drift, uzilish, sakrash, kichik harakat, in_progress, tartibsiz kirish | PASS | pytest (sintetik treklar; 20 test; mutatsiya bilan tekshirildi) |
| Safarlar saqlanadi, yangi nuqta/qoida o'zgarishida qayta quriladi, o'zgarmasa qayta hisoblanmaydi | PASS | pytest (mutatsiya bilan tekshirildi) |
| Kun chegarasi Asia/Tashkent, safar yarim tunda bo'linadi | PASS | pytest |
| Marshrut API: jamlanma, to'xtashlar, RDP soddalashtirish, nuqtalar kursor bilan sahifalanadi | PASS | pytest |
| Eksport CSV (5000+ qator, oqim) va GPX (XML to'g'ri, escape), fayl nomi tozalanadi, auditga yoziladi | PASS | pytest + curl |
| Safar qoidalari: chegaralar, ruxsat (faqat settings.write), audit, tashkilotlararo izolyatsiya | PASS | pytest |
| API vaqtlari har doim UTC zonasi bilan (SQLite zonasiz vaqtni brauzer noto'g'ri o'qirdi) | PASS | pytest (brauzerda topilgan xato, tuzatildi) |
| Frontend: marshrut sahifasi (jamlanma, safar tanlash, URL parametrlari, animatsiya, eksport, xatolar), safarlar jadvali, qoidalar formasi | PASS | Vitest (58 test jami) |
| Animatsiya: interpolatsiya, uzilish va turgan joy siqiladi | PASS | Vitest + brauzerda qo'lda |
| Brauzerda: safarlar, marshrut, tanlangan safar ajratilishi, to'xtashlar, animatsiya | PASS | qo'lda, SINTETIK tarixiy ma'lumot (`scripts/dev_seed_history.py`) |
| Brauzerda fayl yuklash tugmalari | NOT TESTED | brauzerda bosilmadi (fayl yuklaydi); endpoint curl bilan tekshirilgan, frontend yuklash mantig'i Vitest'da |
| Safar aniqlash HAQIQIY qurilma ma'lumotida | NOT TESTED | qurilma yo'q; parametrlar buyurtmachi bilan sozlanadi |
| Katta ma'lumot (oyliklar, minglab transport) tezligi, fon hisoblash | NOT TESTED | PHASE 11/14 |
| PostgreSQL'da (timestamptz, RLS) safarlar | NOT TESTED | PostgreSQL yo'q |
| Marshrut bo'yicha PDF/Excel hisobot | NOT TESTED | PHASE 11 |
| Geozona hodisalari marshrutda | NOT TESTED | PHASE 10 |
| Geozona holat mashinasi: gisterezis, tasdiqlash, birinchi nuqtada hodisasiz, kech nuqta, davomiylik, takror tashriflar, chegarada tebranish (yolg'on hodisasiz) | PASS | pytest (13 test; mutatsiya bilan tekshirildi) |
| Geometriya: ko'pburchak/doira masofa, konkav shakl, o'z-o'zini kesish, yuza | PASS | pytest |
| Geozona jadvali (hafta kuni, yarim tundan o'tuvchi oyna) | PASS | pytest |
| Geozona API: CRUD, validatsiya (15+ noto'g'ri kiritish), arxiv, geometriya o'zgarsa holat nolga tushadi, hodisalar + statistika, tenant izolyatsiyasi, ruxsatlar | PASS | pytest |
| Tezlik/kalit/quvvat/keskin harakat/offline/uzoq to'xtash hodisalari, takrorsiz (state), cooldown, rol/transport/geozona filtrlari | PASS | pytest (5 mutatsiya bilan tekshirildi) |
| Qoidalar API: validatsiya, yozilmagan turlar rad etiladi (SOS, nosozlik), ruxsatlar, tenant izolyatsiyasi, tarix saqlanadi, audit | PASS | pytest |
| Inbox (shaxsiy), o'qilmaganlar soni, o'qildi, yetkazish holati, boshqaruvchi jurnali | PASS | pytest |
| Yetkazish: kanal sozlanmagan bo'lsa halol `skipped`, qayta urinish/backoff/failed, xato matnida token sizmaydi, Telegram HTTP so'rovi, SMTP xabari (header injection himoyasi) | PASS | pytest (soxta transportlar, httpx MockTransport, soxta SMTP) |
| Hodisa mexanizmi xatosi qabulni buzmaydi | PASS | pytest |
| Frontend: geozona muharriri (doira/ko'pburchak, validatsiya, jadval, tahrirlash, arxiv), bildirishnomalar (inbox, qoidalar, hodisalar, jurnal, Telegram, nishon) | PASS | Vitest (77 test jami; xarita komponenti soxtalashtirilgan) |
| Leaflet geozona chegarasi (haqiqiy Leaflet), ErrorBoundary | PASS | Vitest |
| Brauzerda: simulyator -> gateway -> tezlik/kirish/chiqish bildirishnomalari -> nishon -> yetkazish holati; geozona xaritada | PASS | qo'lda (SQLite, xotira shinasi); brauzer testi Leaflet xatosini topdi va tuzatildi |
| Email haqiqiy SMTP serveri bilan | NOT TESTED | SMTP yo'q; faqat soxta SMTP bilan |
| Telegram haqiqiy bot bilan | NOT TESTED | bot tokeni yo'q; faqat MockTransport bilan |
| SMS | NOT TESTED | YOZILMAGAN: provayder tanlanmagan |
| SOS, qurilma nosozligi hodisalari | NOT TESTED | YOZILMAGAN: qurilma hujjati/mezon yo'q |
| Quvvat uzilishi va keskin harakat haqiqiy qurilma ma'lumotida | NOT TESTED | qurilma yo'q |
| Monitor ishchisi Docker Compose servisi sifatida | NOT TESTED | compose'ga hali qo'shilmagan; ishchi kodi va testlari bor |
| Bildirishnomalar WebSocket orqali real vaqtda | NOT TESTED | YOZILMAGAN: 30 s polling |
| Hisobotlar (kunlik/haftalik/oylik, transport, haydovchi, marshrut, masofa, to'xtash, tezlik, geozona, qurilmalar): raqamlar safarlar bilan mos | PASS | pytest + openpyxl bilan fayl ichi tekshirildi |
| Davr hisoblash (hafta dushanbadan, kabisa yili, oy oxiri) | PASS | pytest |
| Fon ishi: navbat, atomik olish (ikki marta bajarilmaydi), qotib qolgan ishni tiklash, eskirgan faylni tozalash | PASS | pytest |
| Hisobot xavfsizligi: tenant izolyatsiyasi (ish + ma'lumot), path traversal himoyasi, formula in'ektsiyasi, xato matnida ichki ma'lumot yo'q, ruxsatlar, 5 ta faol ish limiti, audit | PASS | pytest (4 mutatsiya bilan tekshirildi) |
| PDF yaratish (kirill ismlar bilan), katta PDF rad etilishi | PASS | pytest (Windows Arial shrifti bilan) |
| Excel: birliklar (soat, Toshkent vaqti), JAMI qatorlari, bo'sh transport ko'rinishi | PASS | pytest |
| Analitika API: formulalar (harakat ulushi, faol kunlar, bo'sh turish), filtrlar, limitlar, tenant | PASS | pytest |
| Frontend: hisobot yaratish formasi, validatsiya, holatlar, polling, yuklab olish (token bilan), o'chirish; analitika KPI/grafik/jadval, filtr, xato holati | PASS | Vitest (94 test jami) |
| Yoqilg'i hisoboti va yoqilg'i analitikasi | NOT TESTED | YOZILMAGAN: datchik va kalibrovka ma'lumoti yo'q (UI buni ochiq aytadi) |
| PDF/Excel Linux (Docker) muhitida, shrift topilishi | NOT TESTED | Docker yo'q; Dockerfile'ga `fonts-dejavu-core` qo'shilgan, ishga tushirilmagan |
| Hisobot ishchisi va monitor Docker Compose servislari sifatida | NOT TESTED | compose'ga qo'shilgan, ishga tushirilmagan |
| Katta ma'lumotda (minglab transport, oylik) tezlik, oldindan hisoblash ishchisi | NOT TESTED | PHASE 14 |
| Hisobotlarni jadval bo'yicha avtomatik yuborish (email) | NOT TESTED | YOZILMAGAN |

## PHASE 11+ (SIM olib tashlandi; yangi modullar) — holat

> Yuqoridagi jadvaldagi SIM-karta, "SIM balansi", "SOS/nosozlik/SMS/yoqilg'i YOZILMAGAN" qatorlari eskirgan: SIM moduli **olib tashlandi** (kerak emas), qolganlari quyida yangilandi.

| Modul | Holat | Izoh |
|---|---|---|
| Queclink adapteri (@Track matn, GTFRI/GTSOS/GTIGN/GTIGF/GTPFA) | NOT TESTED (haqiqiy qurilmada) | pytest: hujjat/taxmin asosidagi namunalar; GPS bloki evristik qidiriladi; `verified=False` |
| Sinotrack adapteri (H02 matn `*HQ,...#`) | NOT TESTED (haqiqiy qurilmada) | pytest; ikkilik `$` formati qo'llab-quvvatlanmaydi |
| Concox: signal paketlari (SOS/quvvat uzilishi), kalit holati | NOT TESTED (haqiqiy qurilmada) | pytest; signal baytlari hujjat taxminiga ko'ra |
| SOS hodisasi (Teltonika IO sozlamasi, Concox/Queclink signali), takror bostirish, koordinatasiz holat | PASS (simulyator/pytest) | haqiqiy qurilma tugmasi bilan tekshirilmagan |
| Qurilma nosozligi (GPS koordinatasiz N daqiqa) | PASS (pytest) | mezon sozlanadi |
| SMS (Eskiz): token olish, qayta kirish, telefon tekshiruvi, halol `skipped` | PASS (MockTransport) | haqiqiy Eskiz hisobi bilan NOT TESTED |
| Haydovchi smenasi, smenadan tashqari harakat bildirishnomasi, hisobot/analitika ustunlari | PASS (pytest, Vitest) | |
| Yoqilg'i: datchik manbasi, kalibrovka, quyish/kamayish aniqlash, sarf, bildirishnoma, hisobot, analitika, jonli kartochka | PASS (pytest 11+9+2 test, Vitest, brauzer) | tasodifiy shovqin bilan 200 holatda barqaror; HAQIQIY datchikda NOT TESTED |
| Manzilgacha sarf (to'g'ri chiziq × 1.3) | PASS (taxminiy) | marshrut xizmati ulanmagan; UI buni aytadi |
| 3 til (uz/ru/en) interfeys | PASS | kalit to'liqligi testi; hisobot fayllari matni hozircha o'zbekcha |
| Jonli xarita: transport izi, to'plangan yangilanishlar | PASS (brauzer, Vitest) | |
| Yuk sinovi (SQLite, 1 jarayon) | PASS/CHEKLOV | ~25–35 paket/s, ACK p50 ~0.7 s, p95 ~3.8 s; ko'p qurilma uchun PostgreSQL + bir nechta jarayon kerak |
| PostgreSQL/PostGIS migratsiyasi, RLS | NOT TESTED | PostgreSQL ishga tushirilmagan |
| Docker Compose (gateway, monitor, reports-worker) | NOT TESTED | Docker yo'q |
| SIM balansi | OLINDI | SIM moduli talab qilinmadi |

## PHASE 12–13 (Super Admin, xavfsizlik) — holat

| Modul | Holat | Izoh |
|---|---|---|
| Super Admin API: tashkilotlar (ro'yxat+hisoblagichlar, yaratish+administrator, nomini o'zgartirish, bloklash), global qurilmalar, tizim holati | PASS | pytest (9 test); faqat `super_admin`; audit jurnali |
| Bloklangan tashkilot: kirish rad etiladi (403), mavjud tokenlar darhol ishlamaydi, sessiyalar bekor qilinadi, qurilmalari GPS serverda rad etiladi (`org_blocked`) | PASS | pytest; B tashkiloti ta'sirlanmaydi |
| MFA sirlari bazada Fernet bilan shifrlangan (eski ochiq qiymatlar ham o'qiladi) | PASS | pytest; kalit SECRET_KEY dan olinadi, productionda uzun kalit majburiy |
| `/auth/login` tezlik cheklovi (IP bo'yicha, 429 + Retry-After) | PASS | pytest; xotirada (bitta jarayon) |
| Xavfsizlik sarlavhalari (nosniff, X-Frame-Options, Referrer-Policy, no-store) | PASS | pytest |
| Frontend: Super Admin sahifasi (tashkilotlar, bloklash, yangi tashkilot, qurilmalar, tizim) | PASS | Vitest + brauzer |
| CSRF himoyasi | KERAK EMAS (hozir) | token `Authorization` sarlavhasida; cookie ishlatilsa qayta ko'rib chiqiladi |
| Tezlik cheklovi ko'p jarayonli muhitda (Redis) | NOT TESTED | YOZILMAGAN |
| Fayl yuklash moduli (antivirus/MIME tekshiruvi) | NOT TESTED | YOZILMAGAN: hozir fayl yuklash yo'q |
| Zaxira nusxa (backup) va tiklash | NOT TESTED | YOZILMAGAN |
| Server resurslari (CPU/RAM) va jarayonlar monitoringi | NOT TESTED | YOZILMAGAN: tizim sahifasi faqat baza ko'rsatkichlarini beradi |
