# Hodisalar, geozonalar va bildirishnomalar

## Hodisa turlari va haqiqiy holati
| Tur | Holat | Qanday aniqlanadi | Cheklov |
|---|---|---|---|
| Tezlik oshishi (`speed_limit`) | ✅ | Tezlik > chegara, `min_duration_s` davom etsa; chegaradan 3 km/soat past tushganda qayta ishga tushadi | Har transport uchun alohida chegara = alohida qoidalar (transport filtri bilan) |
| Geozonaga kirish/chiqish | ✅ | Gisterezis + tasdiqlash (pastga qarang) | |
| Kalit yoqildi/o'chirildi | ✅ | Ketma-ket ikki qiymat farq qilsa (birinchi qiymat hodisa emas) | Qurilma kalit (ignition) yubormasa ishlamaydi |
| Aloqa uzildi (`offline`) | ✅ | Monitor: `last_seen_at` dan `offline_minutes` o'tsa, bir marta; aloqa tiklansa qayta qurollanadi | Hech qachon ulanmagan qurilma "uzildi" emas. Monitor ishchisi ishlab turishi shart |
| Uzoq to'xtash (`long_stop`) | ✅ | Monitor: tezlik < 3 km/soat davri `long_stop_minutes` dan oshsa, har davr uchun bir marta | Aloqada bo'lmagan qurilma uchun emas |
| Tashqi quvvat uzildi | ⚠️ | `external_voltage_v` < `min_voltage_v` ga tushganda (Teltonika io66 dan) | Qurilma modeli bo'yicha TEKSHIRILMAGAN; datchik bo'lmasa ishlamaydi |
| Keskin tormozlash/tezlanish | ⚠️ | GPS tezligi farqi / vaqt (km/soat/s), faqat nuqtalar orasi ≤ 3 s bo'lganda | Odatiy 10+ soniyalik intervalda hisoblanmaydi; haqiqiy datchik (akselerometr) emas |
| SOS | ❌ YOZILMAGAN | | Qurilmaga xos signal; protokol hujjati yo'q |
| Qurilma nosozligi | ❌ YOZILMAGAN | | Nosozlik mezoni aniqlanmagan |

Yozilmagan turlar uchun qoida yaratib bo'lmaydi (API 422 beradi, UI ularni o'chirilgan holda "qo'llab-quvvatlanmaydi" deb ko'rsatadi).

## Geozona algoritmi (`services/geofence_engine.py`)
- **Gisterezis** `hysteresis_m` (standart 20 m): nuqta chegaradan kamida shuncha ichkarida bo'lsa "ishonchli ichkarida", kamida shuncha tashqarida bo'lsa "ishonchli tashqarida". Oradagi nuqtalar holatni o'zgartirmaydi va kutilayotgan o'tishni bekor qiladi.
- **Tasdiqlash** `confirm_points` (standart 2): o'tish uchun ketma-ket shuncha ishonchli nuqta kerak. Hodisa vaqti/joyi = birinchi tasdiqlovchi nuqta.
- Birinchi ko'rilgan nuqtada hodisa chiqmaydi. Kech/takror vaqtli nuqtalar e'tiborsiz.
- `exit` hodisasida zonada o'tkazilgan vaqt (`duration_s`) yoziladi; zona statistikasi = chiqishlar soni va yig'indi vaqt.
- **Jadval** (Asia/Tashkent): oyna tashqarisidagi hodisalar yoziladi (`in_schedule=false`), lekin bildirishnoma yuborilmaydi. Yarim tundan o'tuvchi oyna (22:00–06:00) boshlanish kuniga tegishli.
- Doira: masofa = haversine − radius. Ko'pburchak: nuqtadan eng yaqin qirragacha masofa (lokal metrik proyeksiya), ichkarida/tashqarida — ray casting. O'z-o'zini kesuvchi va yuzasi < 100 m² ko'pburchak rad etiladi.
- Geometriya o'zgarganda joriy holatlar nolga tushadi (eskirgan "ichkarida" bayrog'i yolg'on hodisa bermasin).
- Ko'p transport uchun bir zona: `all_vehicles` yoki aniq ro'yxat.

## Bildirishnomalar
- Hodisa → mos yoqilgan qoidalar (tur + transport filtri + geozona filtri) → qabul qiluvchilar (qoidadagi rollar, faol foydalanuvchilar) → har biriga `notifications` yozuvi + kanal bo'yicha `notification_deliveries`.
- **Hodisalar (`events`) faqat mos qoida bor bo'lsa saqlanadi** (shovqinni cheklash). Geozona kirish/chiqishi har doim saqlanadi.
- **Cooldown** (standart 300 s, qoidada sozlanadi) tezlik, keskin harakat, offline, uzoq to'xtash uchun: bir qoida+transport uchun takror bildirishnoma yuborilmaydi (hodisa baribir yoziladi).
- Inbox shaxsiy: har kim faqat o'zinikini ko'radi/o'qiydi.

### Kanallar (halol holat)
| Kanal | Ishlashi uchun | Aks holda |
|---|---|---|
| Veb | hech narsa | — |
| Email | `SMTP_HOST`, `SMTP_FROM` (+ `SMTP_USER/PASSWORD`, `SMTP_PORT`, `SMTP_STARTTLS`) | yetkazish `skipped: SMTP sozlanmagan` |
| Telegram | `TELEGRAM_BOT_TOKEN` + foydalanuvchi o'z chat ID sini kiritgan | `skipped: ...` sababi bilan |
| SMS | **provayder tanlanmagan, yozilmagan** | har doim `skipped: SMS provayder ulanmagan` |

Tashqi kanal `pending` holatda yaratiladi, monitor ishchisi (`python -m workers.monitor`, har 30 s) yuboradi. Xatoda 3 martagacha qayta uriniladi (2, 4 daqiqa kechikish bilan), keyin `failed`. Xato izohlariga URL/token/parol yozilmaydi.
Yetkazish holati foydalanuvchiga (o'z bildirishnomasi uchun) va boshqaruvchilarga (jurnal) ko'rinadi.

## Ishga tushirish
- Productionda: `gps-gateway` (hodisalar nuqta kelganda hisoblanadi) va **`python -m workers.monitor`** (offline/uzoq to'xtash + tashqi yetkazish) alohida servislar. Docker Compose'ga monitor servisi qo'shilishi kerak (hozircha qo'shilmagan).
- Dev: `EMBEDDED_GATEWAY=true` bo'lsa monitor ham API jarayonida (5 s interval) ishlaydi.

## Ma'lum cheklovlar
- Bildirishnomalar real vaqtda WebSocket orqali PUSH qilinmaydi: frontend o'qilmaganlar sonini har 30 s da so'raydi.
- Foydalanuvchi bildirishnoma sozlamalari (tinch soatlar va h.k.) yo'q; qabul qiluvchilar qoida bo'yicha rol asosida.
- Tezlik chegarasi har transport uchun alohida maydon emas, transport filtrli alohida qoida orqali (buyurtmachi talabi aniqlanmagan: savol 17).
- Hodisa detektorlari kech paketlarni (oxirgi koordinatadan eski) hisobga olmaydi.
