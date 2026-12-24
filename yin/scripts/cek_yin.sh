#!/data/data/com.termux/files/usr/bin/bash
cd ~/server_ai || exit 1
set -a; . ~/server_ai/storage/.env 2>/dev/null; set +a
cek() { if eval "$2" >/dev/null 2>&1; then echo "OK   $1"; else echo "GAGAL $1"; fi; }

cek "API key sudah diganti" '[ -n "$API_SECRET_KEY" ] && [ "$API_SECRET_KEY" != GANTI ]'
cek "Server menjawab" 'curl -fsS -m 15 -H "X-API-Key: $API_SECRET_KEY" http://127.0.0.1:8000'
cek "Cron aktif" 'pgrep crond'
