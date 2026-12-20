#!/bin/sh
# Zaxira nusxadan tiklash. FAQAT bo'sh/yangi bazaga (mavjud ma'lumotni O'CHIRADI: --clean). Foydalanish: scripts/restore.sh /backups/navoi_gps_XXXX.dump
set -eu
[ $# -eq 1 ] || { echo "foydalanish: $0 <dump fayli>"; exit 2; }
echo "DIQQAT: '$1' dan tiklanadi, mavjud ma'lumot o'chadi. Davom etish uchun 'YES' yozing:"; read ans; [ "$ans" = "YES" ] || exit 1
PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h "${PGHOST:-postgres}" -U navoi -d navoi_gps --clean --if-exists --no-owner "$1"
echo "tiklandi. Keyin: qator sonlarini tekshiring (docs/RUNBOOK.md)."
