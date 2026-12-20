#!/bin/sh
# Kunlik PostgreSQL zaxira nusxasi (pg_dump, custom format) va eski nusxalarni tozalash.
# Docker Compose 'backup' servisi ishga tushiradi. Tiklash: scripts/restore.sh va docs/RUNBOOK.md.
# DIQQAT: bu faqat mantiqiy nusxa (RPO ~ 24 soat). Kam yo'qotish uchun WAL arxivlash (PITR) alohida sozlanadi: docs/RUNBOOK.md.
set -eu
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
mkdir -p /backups
while true; do
  f="/backups/navoi_gps_$(date -u +%Y%m%dT%H%M%SZ).dump"
  if PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h postgres -U navoi -d navoi_gps -Fc -f "$f.tmp"; then
    mv "$f.tmp" "$f"; echo "backup ok: $f ($(du -h "$f" | cut -f1))"
  else
    rm -f "$f.tmp"; echo "BACKUP XATOSI" >&2
  fi
  find /backups -name 'navoi_gps_*.dump' -mtime +"$KEEP_DAYS" -delete
  sleep "$INTERVAL"
done
