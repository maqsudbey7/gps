# NAVOI GPS EXPORT

GPS monitoring va transport boshqaruv platformasi (FastAPI + PostgreSQL/PostGIS + React). Bosqichma-bosqich ishlab chiqilmoqda.

> **Holat: ishlab chiqish jarayonida (PHASE 1–11 / 15). Production-ready EMAS.**
> Haqiqiy GPS qurilmasi, PostgreSQL va Docker bilan hali sinalmagan. Aniq holat: [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) (har bir talab PASS / NOT TESTED).

## Nima tayyor

| Bosqich | Mazmun | Holat |
|---|---|---|
| 1 | Arxitektura, ER diagramma, buyurtmachi savollari | [docs/PHASE1_ARCHITECTURE.md](docs/PHASE1_ARCHITECTURE.md) |
| 2–3 | Modellar, migratsiya, login, JWT (refresh rotation), 2FA, RBAC, tenant izolyatsiyasi | sinalgan (SQLite) |
| 4–6 | Frontend, dashboard, transport, haydovchi, GPS qurilma | sinalgan |
| 7 | GPS protokol: Teltonika Codec 8/8E, Concox GT06, ingest, TCP server | **haqiqiy qurilmada tekshirilmagan** ([docs/GPS_PROTOCOLS.md](docs/GPS_PROTOCOLS.md)) |
| 8 | Jonli xarita, WebSocket | sinalgan (simulyator bilan) |
| 9 | Safarlar, marshrut tarixi, animatsiya, CSV/GPX eksport | sinalgan ([docs/FORMULAS.md](docs/FORMULAS.md)) |
| 10 | Geozonalar, hodisalar, bildirishnomalar (veb; email/Telegram sozlansa) | sinalgan ([docs/EVENTS_NOTIFICATIONS.md](docs/EVENTS_NOTIFICATIONS.md)) |
| 11 | Hisobotlar (PDF/Excel, fon ishchisi) va analitika | sinalgan ([docs/FORMULAS.md](docs/FORMULAS.md)); yoqilg'i hisoboti **yozilmagan** |
| 12–15 | Super Admin, xavfsizlik/optimizatsiya, yuklama testi, deploy | **hali boshlanmagan** |

**Yozilmagan**: UDP, operator API, Super Admin paneli (PHASE 12), xavfsizlikni kuchaytirish (PHASE 13), PostgreSQL/Docker sinovi (PHASE 14–15). SIM moduli talab qilinmagani uchun olib tashlandi.

## Tez ishga tushirish (dev, Docker/PostgreSQL/Redis'siz)

Talab: Python 3.12+, Node 20+.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
cd frontend; npm install; cd ..

$env:DATABASE_URL="sqlite+aiosqlite:///./dev.db"; $env:LIVE_BUS="memory"; $env:EMBEDDED_GATEWAY="true"
$env:PYTHONPATH="."
.\.venv\Scripts\python scripts\dev_seed.py            # test tashkilot + foydalanuvchi + demo qurilma
.\.venv\Scripts\python scripts\dev_seed_history.py    # bugungi SINTETIK GPS tarixi (safarlar uchun)
.\.venv\Scripts\python -m uvicorn main:app --port 8000
# boshqa oynada:
cd frontend; npm run dev                              # http://localhost:5173
# jonli harakat uchun (TAQLIDCHI qurilma, haqiqiy emas):
.\.venv\Scripts\python scripts\simulate_device.py
```

Dev kirish: `admin@test.uz` / `Dev-Password-123` (faqat `scripts/dev_seed.py` yaratadigan **test** hisob; productionda ishlatilmaydi, `APP_ENV=development` bo'lmasa seed ishlamaydi).

## Testlar

```powershell
.\.venv\Scripts\python -m pytest -q        # backend: 234 test
cd frontend; npm test                      # frontend: 77 test
```

## Tuzilma

`main.py`, `database.py`, `routers/`, `models/`, `schemas/`, `services/` — backend (loyiha ildizida, `app/` yo'q) · `gps_gateway/` — GPS TCP server va protokol adapterlari · `workers/` — fon ishchilari · `frontend/` — React + TypeScript + Vite + Tailwind · `alembic/` — migratsiya · `docs/` — hujjatlar.

## Ma'lum cheklovlar

- Migratsiya (PostGIS, partition, RLS) va Docker Compose **yozilgan, lekin hech qachon ishga tushirilmagan**.
- Netlify kabi statik hosting faqat frontend'ni joylaydi; backend (API, WebSocket, GPS TCP server) alohida server talab qiladi.
