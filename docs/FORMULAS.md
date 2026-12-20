# Hisoblash formulalari (safarlar, marshrut)

Barcha vaqtlar UTC da saqlanadi; kun chegarasi va ko'rsatish **Asia/Tashkent (UTC+5, yozgi vaqtsiz)**.
Manba kodi: `services/trip_detection.py` (sof funksiyalar, testlar: `tests/test_trip_detection.py`).

## Sozlanadigan qoidalar (tashkilot darajasida, `PUT /trips/rules`)
| Qoida | Standart | Chegara | Ma'nosi |
|---|---|---|---|
| `moving_speed_kmh` | 3 | 1–30 | Shu tezlikdan past nuqta "turibdi" |
| `min_stop_seconds` | 300 | 30–7200 | Shuncha vaqt turilsa safar tugaydi, to'xtash yoziladi |
| `min_trip_distance_m` | 300 | 50–5000 | Undan qisqa harakat safar emas (drift) |
| `min_trip_duration_s` | 60 | 10–3600 | Undan qisqa safar tashlanadi |
| `max_gap_seconds` | 1800 | 60–14400 | Ma'lumotda shundan katta uzilish safarni bo'ladi |
| `pause_min_seconds` | 60 | 10–1800 | Safar ichida shundan uzun turish "qisqa to'xtash" |

Qoida o'zgarsa, ta'sirlangan kunlar keyingi so'rovda avtomatik qayta hisoblanadi (qoidalar hash'i saqlanadi).

## Nuqta harakatdami
`speed` = qurilma bergan tezlik; yo'q bo'lsa oldingi nuqtadan hisoblangan: `v = masofa / dt * 3.6` (agar `0 < dt <= max_gap` va `v <= 350`).
Nuqta harakatda ⇔ `speed >= moving_speed_kmh`.

## Masofa
`haversine(a, b) = 2R·asin(√(sin²(Δφ/2) + cosφa·cosφb·sin²(Δλ/2)))`, `R = 6 371 008.8 m`.
Safar masofasi = ketma-ket nuqtalar orasidagi segmentlar yig'indisi, quyidagilar **hisobga olinmaydi**:
- `dt <= 0` yoki `dt > max_gap_seconds` (aloqa uzilishi ichida bosib o'tilgan yo'l noma'lum),
- hisoblangan tezlik `> 350 km/soat` (GPS sakrashi),
- segment `< 10 m` (GPS shovqini).
Ingest tomonidan `suspect_jump` deb belgilangan nuqtalar safar hisobiga umuman kirmaydi (xaritada/CSV'da ko'rinadi).

## Safar chegaralari
1. Safar birinchi "harakatda" nuqtada boshlanadi; boshlanish nuqtasi = undan oldingi oxirgi "turgan" nuqta (agar uzilishsiz bo'lsa).
2. Birinchi turgan nuqtadan boshlab **kuzatilgan** turish oralig'i (birinchi va oxirgi turgan nuqta vaqtlari farqi) `>= min_stop_seconds` bo'lsa, safar shu birinchi turgan nuqtada (kelgan joy) tugaydi.
3. `max_gap_seconds` dan katta uzilishda safar uzilishdan oldingi oxirgi nuqtada tugaydi va `incomplete = true`.
4. Quyidagilardan biri bajarilmasa nomzod tashlanadi: `masofa >= min_trip_distance_m`, `davomiylik >= min_trip_duration_s`, `extent >= min_trip_distance_m / 2`
   (`extent` = boshlanish nuqtasidan eng uzoq nuqtagacha masofa: joyida tebranayotgan GPS uzun "yo'l" yig'sa ham safar bo'lmaydi).
5. Kun yarim tunda (Toshkent) bo'linadi: tunni kesib o'tgan safar ikki kunga ikki safar bo'lib yoziladi.

## Safar ko'rsatkichlari
| Ko'rsatkich | Formula |
|---|---|
| `duration_s` | `tugash − boshlanish` |
| `moving_s` | segmentlar `dt` yig'indisi, bunda segmentning oxirgi nuqtasi "harakatda" va `0 < dt <= max_gap` |
| `max_speed_kmh` | safar nuqtalaridagi eng katta tezlik (qurilma tezligi, yo'q bo'lsa hisoblangani) |
| `avg_speed_kmh` | `distance_km / (moving_s / 3600)` (**harakatlanish vaqti bo'yicha**, to'xtashlar kirmaydi); `moving_s = 0` bo'lsa bo'sh |
| `stops_count` | safar ichida, safar chegarasiga tegmaydigan, `>= pause_min_seconds` davom etgan turish oraliqlari soni |
| `in_progress` | oxirgi nuqta `online_max_minutes` dan yangi **va** safar tugaganiga `< min_stop_seconds` o'tgan **va** `incomplete = false` |

## To'xtashlar (`stops`)
Saqlangan safarlar orasidagi (va kun boshi/oxiridagi) harakatsiz oraliq, **kuzatilgan davomiylik `>= min_stop_seconds`** bo'lsa yoziladi.
- Davomiylik = oxirgi turgan nuqta − birinchi turgan nuqta.
- Oraliqda `max_gap` dan katta uzilish bo'lsa, faqat uzilishgacha qismi hisoblanadi.
- Oxirgi to'xtash ma'lumot oxirigacha davom etsa `departed_at = null` ("hozir ham turibdi").
- `ignition_on` = oraliqdagi nuqtalardan kamida bittasida kalit yoqilgan (kalit ma'lumoti bo'lmasa bo'sh).
- Safar sifatida tashlangan qisqa harakat atrofidagi turishlar bitta to'xtashga qo'shiladi.

## Marshrut jamlanmasi (`/vehicles/{id}/route`)
`distance_km`, `moving_s` — davrdagi safarlar yig'indisi; `stopped_s` — to'xtashlar yig'indisi; `max_speed_kmh` — barcha nuqtalar bo'yicha;
`avg_speed_kmh = distance_km / (moving_s/3600)`. Xarita chizig'i Ramer–Douglas–Peucker bilan soddalashtiriladi (`max_points` gacha, standart 3000;
`eps` 2 m dan ikki barobar oshib boradi); birinchi va oxirgi nuqta saqlanadi. Hisob-kitob soddalashtirilgan emas, to'liq nuqtalar bo'yicha.

## Ma'lum cheklovlar
- Kun yarim tunda bo'linadi (safar ikkiga bo'linadi).
- Marshrut/nuqtalar/eksport bir so'rovda ko'pi bilan 7 kun; safarlar ro'yxati — transport bilan 31 kun, transportsiz 3 kun.
- Faqat tezlik/joylashuvga tayanadi; kalitga (ignition) asoslangan safar aniqlash yo'q.
- Avtomatik fon hisoblash yo'q: kunlar so'rov paytida (yangi nuqta kelgan bo'lsa) qayta quriladi. Katta flotda fon ishchisi PHASE 11 da.
- Haqiqiy qurilma ma'lumotida parametrlar (ayniqsa `moving_speed_kmh`, `min_stop_seconds`) buyurtmachi bilan tekshirilishi kerak.
