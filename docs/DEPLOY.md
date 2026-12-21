# Doimiy ishga tushirish (internetda 24/7)

**Holat: NOT TESTED** — bu muhitda Docker va haqiqiy server yo'q. Quyidagi qadamlar yozilgan, `.env` yaratish, admin yaratish (SQLite) va ilova roli SQL'i (PostgreSQL 16) alohida sinalgan; `docker compose up` HALI HECH QACHON ishga tushirilmagan. Birinchi deployda xato chiqsa, `docker compose logs` natijasini yuboring.

## Qayerga qo'yish
GPS qurilmalari TCP orqali **5027/5023/5026/5013** portlariga ulanadi — Netlify/Vercel/Render kabi "faqat sayt" xostinglari buni **qila olmaydi**. Kerak: o'zingizning serveringiz yoki VPS (Ubuntu 22.04+, 2 CPU / 4 GB RAM dan boshlab, public IP).
- O'z serveringiz bo'lsa — shuni ishlating (portlarni routerda oching).
- VPS: Hetzner, DigitalOcean, Contabo va h.k. (hisobni o'zingiz ochasiz; men hisob ocha olmayman).

## Qadamlar (serverda)
```sh
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
git clone https://github.com/maqsudbey7/gps.git && cd gps && git checkout feat/phase-11-reports-analytics
sh deploy/setup.sh gps.sizning-domeningiz.uz     # domen bo'lmasa: sh deploy/setup.sh
```
Skript so'raydi: **admin paroli** (10+ belgi, katta+kichik harf+raqam). Qolgan sirlar tasodifiy yaratiladi (`.env`, 600 ruxsat).

## Login va parol (hamma joyda bir xil)
| Rol | Login | Parol |
|---|---|---|
| Tashkilot administratori | `admin@navoi.uz` | siz kiritgan parol |
| Super Admin | `root@navoi.uz` | **o'sha parol** |

Lokal demoda (`scripts/dev_seed.py`) ham xuddi shu loginlar, paroli `Dev-Password-123` (faqat o'z kompyuteringizda).
**Nega "admin/admin" qo'yilmadi:** internetdagi serverda hammaga ma'lum parol bir necha daqiqada buziladi va barcha mashinalar joylashuvi ochiladi. Shu sababli parol serverda siz tomondan bir marta belgilanadi.
Parolni almashtirish: `.env` da `ADMIN_PASSWORD` ni o'zgartiring, `BOOTSTRAP_RESET_PASSWORD=1 docker compose run --rm migrate`.

## Qurilmani ulash
Qurilmada server manzili = serveringiz IP/domeni, port = protokolga qarab (Teltonika 5027, Concox 5023, Queclink 5026, Sinotrack 5013). Server firewall'ida shu 4 port + 80 + 443 ochiq bo'lsin.

## Nima ishlashini tekshirish
`docker compose ps` (hammasi healthy), `https://domen/api/v1/health/ready`.
Zaxira nusxa: avtomatik (`backups` hajmi, 14 kun); **serverdan tashqariga ko'chirish hali yo'q** — alohida qiling.

## Kichik server rejimi (SMALL_DEPLOY) — 1 CPU / 1 GB serverda ishga tushirilgan
`SMALL_DEPLOY=1 EMBEDDED_GATEWAY=1 LIVE_BUS=memory` + SQLite: gateway, monitor va hisobotlar API jarayoni ichida (≈70 MB). Systemd: `MemoryMax=330M` (boshqa xizmatlarni himoya qiladi). Caddy: `gps.<ip>.sslip.io`. **Katta yuk va ko'p qurilma uchun EMAS** (SQLite, bitta jarayon); keyin yuqoridagi to'liq Docker tizimiga o'tiladi. Haqiqiy qurilma bilan hali sinalmagan.
