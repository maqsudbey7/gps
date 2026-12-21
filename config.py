from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://navoi:change_me@localhost:5432/navoi_gps"
    redis_url: str = "redis://localhost:6379/0"
    maintenance_database_url: str = ""   # partitsiya yaratish/tashlash (DDL) jadval egasi huquqini talab qiladi; API/gateway roli egasi EMAS. Bo'sh bo'lsa DATABASE_URL
    secret_key: str = "dev-only-change-me"
    secret_key_previous: str = ""        # kalit aylantirish: eski SECRET_KEY (MFA sirlarini ochish uchun); yangi yozuvlar yangi kalit bilan
    trusted_proxies: str = ""            # vergul bilan IP/CIDR: faqat shulardan kelgan X-Forwarded-For ga ishoniladi (masalan "10.0.0.0/8,172.16.0.0/12")
    sensitive_rate_limit_per_min: int = 10  # parol tiklash va MFA tasdiqlash: bir IP dan; 0 = o'chirilgan (testlar)
    login_rate_limit_per_min: int = 20  # bir IP dan /auth/login; 0 = o'chirilgan (testlar)
    timezone: str = "Asia/Tashkent"
    # Qurilma holati chegaralari (daqiqa) — TAXMIN, tashkilot darajasida o'zgartiriladi
    online_max_minutes: int = 5
    stale_max_minutes: int = 30
    # GPS gateway
    gateway_host: str = "0.0.0.0"
    teltonika_port: int = 5027
    concox_port: int = 5023
    queclink_port: int = 5026
    sinotrack_port: int = 5013
    gateway_enabled_protocols: str = "teltonika,concox,queclink,sinotrack"
    gateway_idle_timeout_s: int = 300
    gateway_login_timeout_s: int = 30       # login qilmagan ulanish shuncha soniyadan keyin uziladi (sekin ulanish hujumidan himoya)
    gateway_max_connections: int = 20000    # har protokol serveri uchun umumiy ulanishlar
    gateway_max_connections_per_ip: int = 1000  # bir IP dan (mobil operator NAT orqasida ko'p qurilma bo'lishi mumkin, shuning uchun katta)
    gateway_max_frames_per_s: int = 100
    gateway_max_auth_failures: int = 5
    gateway_block_minutes: int = 10
    raw_packet_log: str = "all"  # all | errors
    raw_packet_retention_days: int = 14     # xom paket logi shuncha kundan keyin o'chiriladi (0 = o'chirmaslik)
    gps_retention_days: int = 0             # gps_points: shu kundan eski OYLIK partitsiyalar tashlanadi. 0 = hech qachon (ma'lumotni yo'qotish ixtiyoriy yoqiladi)
    partition_months_ahead: int = 3         # oldindan yaratiladigan oylik partitsiyalar
    # Bildirishnoma kanallari (bo'sh = o'chiq; "tashqi xizmat faqat kerakli ruxsat/API bo'lsa ishlaydi")
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    telegram_bot_token: str = ""
    eskiz_email: str = ""        # SMS provayderi: Eskiz.uz (hisob ma'lumotlari bo'sh bo'lsa SMS o'chiq)
    eskiz_password: str = ""
    eskiz_from: str = "4546"
    reports_dir: str = "./reports_data"
    report_retention_days: int = 30
    report_font_regular: str = ""   # ixtiyoriy: kirill harflarini qo'llaydigan TTF yo'li
    report_font_bold: str = ""
    embedded_gateway: bool = False  # FAQAT development: gateway API jarayoni ichida (Redis/Docker'siz sinash uchun)
    small_deploy: bool = False      # KICHIK SERVER: gateway+monitor+hisobotlar API jarayoni ichida, SQLite, xotira shinasi. Productionda ham ruxsat (bitta server, ~100-200 MB). Katta yuk uchun EMAS.
    live_bus: str = "redis"  # redis | memory (memory faqat dev/test)

    @model_validator(mode="after")
    def _prod_secret(self):
        if self.app_env != "development" and (len(self.secret_key) < 32 or self.secret_key.startswith("dev-only")):
            raise ValueError("SECRET_KEY productionda kamida 32 belgili tasodifiy qiymat bo'lishi kerak")
        return self


settings = Settings()
