# GPS protokollar: holat va taxminlar

**Hech bir adapter hozircha `verified` emas.** Ular haqiqiy qurilma bilan sinalmagan. `verified=True`
faqat real qurilmada sinov o'tgach, qo'lda va shu hujjatda sana bilan belgilanadi.

| Adapter | Holat | Nima sinalgan | Nima sinalmagan |
|---|---|---|---|
| Teltonika Codec 8 / 8E (TCP) | Yozilgan, qurilmada TEKSHIRILMAGAN | Hujjatdagi namuna paket (CRC mos), o'zim yig'gan paketlar, buzuq paketlar, oqim bo'linishi | Haqiqiy FMB qurilma, IO ID'larning aniq model bo'yicha ma'nosi |
| Concox / GT06 (TCP) | Yozilgan, qurilmada TEKSHIRILMAGAN, **Teltonika'dan ham kamroq ishonchli** | Login namunasi (CRC mos), o'zim yig'gan lokatsiya paketlari | Lokatsiya namunasi hujjatdan olinmagan, model/firmware farqlari |
| Teltonika Codec 16, UDP | YOZILMAGAN | | |
| Queclink | YOZILMAGAN (protokol hujjati yo'q) | | |
| Sinotrack | YOZILMAGAN (protokol hujjati yo'q) | | |
| Umumiy UDP server | YOZILMAGAN | | |

## Teltonika — nimaga tayanamiz
- Freym va CRC-16/ARC: Teltonika "Data Sending Protocols" hujjati (Codec 8/8E). Namuna paket (CRC `0xC7CF`,
  uzunlik 54) dekoder tomonidan to'g'ri o'qiladi va CRC mos keladi. Namunani hujjatdan emas, xotiradan
  tikladim; CRC mosligi uning ichki izchilligini tasdiqlaydi, lekin hujjat bilan qayta solishtirish tavsiya etiladi.
- IO ID'lar (**modelga qarab tekshirilsin**): 239 = Ignition, 240 = Movement, 66 = tashqi kuchlanish (mV),
  67 = batareya kuchlanishi (mV). Qolgan barcha IO xom holda `sensors.io_<id>` ga saqlanadi, hech narsa yo'qolmaydi.
- Koordinatasiz yozuv (sun'iy yo'ldosh 0 yoki 0,0) `gps_points`ga yozilmaydi, lekin ACK qilinadi.

## Concox — nimaga tayanamiz va nima noma'lum
- Freym: `7878 | L | protokol | kontent | serial | CRC(X-25) | 0D0A`. Login namunasi (`8CDD`) mos keladi.
- Lokatsiya (0x12/0x22): sana-vaqt 6 bayt UTC, sun'iy yo'ldoshlar, lat/lon = qiymat/1 800 000, tezlik, kurs+holat so'zi.
  Yarim shar va "GPS aniqlangan" bitlari ommaviy tavsifdan olingan.
- **Noma'lum / dekodlanmaydi:** ACC (ignition), batareya, signal darajasi, alarm paketlari (0x16/0x26),
  uzun freym (0x7979). Lokatsiyaga javob yuborilmaydi: ba'zi modellar javob talab qilishi mumkin.

## Qabul qoidalari (hammasi testlangan)
| Holat | Xatti-harakat |
|---|---|
| Noma'lum IMEI / arxivdagi / nofaol qurilma / protokol mos emas | Rad etiladi, ulanish yopiladi, `raw_packets`ga yoziladi |
| 5 marta muvaffaqiyatsiz login (bir IP) | IP 10 daqiqaga bloklanadi |
| Noto'g'ri CRC | Teltonika: ACK=0 (qurilma qayta yuboradi), ulanish ochiq. Concox: tashlanadi |
| Buzilgan sarlavha / haddan katta paket / login yo'q | Ulanish yopiladi |
| Dublikat `(device_id, gps_time)` | ACK qilinadi, saqlanmaydi |
| Kech paket | Saqlanadi (`sensors.late`), oxirgi joylashuv va jonli xarita o'zgarmaydi |
| Tartibsiz paket ichidagi yozuvlar | Vaqt bo'yicha tartiblanadi |
| lat/lon diapazondan tashqari, NaN, tezlik >400 yoki <0, kelajakdagi vaqt (>5 daq), 2015 dan oldingi vaqt | Saqlanmaydi, ACK qilinadi, `invalid_data` |
| Ketma-ket nuqtalar orasida >350 km/soat | Saqlanadi, `sensors.suspect_jump=true` (safar aniqlashda e'tiborga olinadi) |
| Baza ishlamayapti | ACK=0, qurilma o'z buferidan qayta yuboradi |
| Redis (publish) ishlamayapti | Saqlash davom etadi |
| Bir IMEI qayta ulansa | Eski ulanish yopiladi |
| Bo'sh turish > 300 s | Ulanish yopiladi |
| Kadr tezligi > 100/s (ulanish boshiga) | Ulanish uzilar |

## Real qurilma bilan sinov rejasi (PHASE 15)
1. Qurilmani konfiguratsiya qiling: server IP/domen, port (Teltonika 5027, Concox 5023), TCP.
2. DB'da qurilmani IMEI va to'g'ri `protocol` bilan ro'yxatdan o'tkazing.
3. `raw_packet_log=all` bilan ulaning; `/devices/{id}/diagnostics` da paketlar kelishini tekshiring.
4. Koordinatani xaritadagi haqiqiy joy bilan solishtiring; tezlik, kurs, ignition qiymatlarini qurilma o'rnatilgan
   mashina bilan tekshiring.
5. Aloqani uzib (tunnel/antenna) bufer yuborilishini va dublikat/kech paketlar to'g'ri ishlashini tekshiring.
6. Natijani shu hujjatga yozib, keyin `verified=True` qiling.

## Dev rejimida Redis/Docker'siz sinash
```powershell
$env:DATABASE_URL="sqlite+aiosqlite:///./dev.db"; $env:LIVE_BUS="memory"; $env:EMBEDDED_GATEWAY="true"
python -m uvicorn main:app --port 8000          # API + ichki gateway (:5027, :5023)
python scripts/simulate_device.py --count 60    # TAQLIDCHI qurilma (haqiqiy emas)
```
`EMBEDDED_GATEWAY` faqat `APP_ENV=development` da ishlaydi. Productionda gateway alohida servis va Redis shart.
