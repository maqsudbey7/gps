#!/bin/sh
# Serverda BIR MARTA: sh deploy/setup.sh [domen] [admin-email]
#  - .env ni tasodifiy sirlar bilan yaratadi (mavjud bo'lsa tegmaydi)
#  - sertifikat: domen berilsa Let's Encrypt (80-port bo'sh bo'lishi va domen shu serverga qaratilgan bo'lishi kerak), bo'lmasa o'z-imzoli (brauzer ogohlantiradi)
#  - docker compose up -d --build
set -eu
cd "$(dirname "$0")/.."
DOMAIN="${1:-}"
rnd() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }

if [ ! -f .env ]; then
  echo "Admin paroli (kamida 10 belgi, katta+kichik harf+raqam; ikkala admin uchun bir xil):"
  stty -echo 2>/dev/null || true; read -r ADMIN_PASSWORD; stty echo 2>/dev/null || true
  case "$ADMIN_PASSWORD" in *'|'*|*'&'*|*'\\'*|*' '*) echo "Parolda | & \\ va bo'sh joy bo'lmasin"; exit 1;; esac
  PG=$(rnd 24); APPPW=$(rnd 24); RD=$(rnd 24); SK=$(rnd 48)
  sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$PG|" \
      -e "s|^APP_DB_PASSWORD=.*|APP_DB_PASSWORD=$APPPW|" \
      -e "s|^DATABASE_URL=.*|DATABASE_URL=postgresql+asyncpg://navoi_app:$APPPW@postgres:5432/navoi_gps|" \
      -e "s|^REDIS_PASSWORD=.*|REDIS_PASSWORD=$RD|" \
      -e "s|^REDIS_URL=.*|REDIS_URL=redis://:$RD@redis:6379/0|" \
      -e "s|^SECRET_KEY=.*|SECRET_KEY=$SK|" \
      -e "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=$ADMIN_PASSWORD|" \
      -e "s|^ADMIN_EMAIL=.*|ADMIN_EMAIL=${2:-admin@navoi.uz}|" .env.example > .env
  chmod 600 .env
  echo ".env yaratildi (sirlar tasodifiy). Uni HECH KIMGA yubormang va git'ga qo'shmang."
fi

mkdir -p deploy/certs
if [ ! -f deploy/certs/fullchain.pem ]; then
  if [ -n "$DOMAIN" ]; then
    docker run --rm -p 80:80 -v "$PWD/deploy/certs-le:/etc/letsencrypt" certbot/certbot certonly --standalone -d "$DOMAIN" \
      --agree-tos --register-unsafely-without-email --non-interactive
    cp "deploy/certs-le/live/$DOMAIN/fullchain.pem" "deploy/certs-le/live/$DOMAIN/privkey.pem" deploy/certs/
  else
    echo "Domen berilmadi: o'z-imzoli sertifikat yaratilmoqda (faqat sinov uchun)"
    openssl req -x509 -nodes -newkey rsa:2048 -days 365 -subj "/CN=navoi-gps" \
      -keyout deploy/certs/privkey.pem -out deploy/certs/fullchain.pem
  fi
fi

docker compose up -d --build
echo "Tayyor. Tekshirish: docker compose ps   |   loglar: docker compose logs -f backend"
echo "Kirish: https://${DOMAIN:-SERVER_IP}  (login: admin@navoi.uz yoki root@navoi.uz, parol: o'zingiz kiritgan)"
