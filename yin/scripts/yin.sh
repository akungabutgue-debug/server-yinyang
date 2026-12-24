#!/data/data/com.termux/files/usr/bin/bash
# Pakai: bash yin.sh <perintah>

c_install() (
set -e
pkg update -y
pkg install -y python rust binutils openssh cloudflared tmux cronie rclone tar rsync curl termux-api
pip install fastapi uvicorn requests python-dotenv
chmod 600 ~/server_ai/storage/.env
chmod +x ~/server_ai/yin.sh ~/.termux/boot/*.sh 2>/dev/null || true
(crontab -l 2>/dev/null | grep -v server_ai || true
 echo "*/10 * * * * bash $HOME/server_ai/yin.sh rawat"
 echo "0 3 * * * bash $HOME/server_ai/yin.sh backup") | crontab -
pkg clean
echo "Selesai. Isi ~/server_ai/storage/.env lalu jalankan: bash ~/server_ai/yin.sh start"
)

c_start() (
termux-wake-lock
pgrep crond >/dev/null || crond
sshd
set -a; . ~/server_ai/storage/.env; set +a
tmux has-session -t yin 2>/dev/null || tmux new -d -s yin "cd ~/server_ai/core && uvicorn master:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log >> ../server.log 2>&1"
if [ -n "$CLOUDFLARE_TUNNEL_NAME" ]; then
  tmux has-session -t cf 2>/dev/null || tmux new -d -s cf "cloudflared tunnel run --url http://127.0.0.1:8000 $CLOUDFLARE_TUNNEL_NAME"
fi
)

c_rawat() (
cd ~/server_ai || exit 1
[ -e .restore ] && exit 0
set -a; . storage/.env; set +a
T=$(timeout 20 termux-battery-status 2>/dev/null | sed -n 's/.*"temperature": *\([0-9]*\).*/\1/p')
[ -n "$T" ] && [ "$T" -ge 42 ] && bash ~/server_ai/yin.sh notif "Samsung panas (${T} C): cabut charger sebentar dan pindahkan ke tempat sejuk"
hidup() { curl -fsS -m 10 http://127.0.0.1:8000/ >/dev/null; }
if ! hidup && { sleep 20; ! hidup; }; then
  tmux kill-session -t yin 2>/dev/null
  bash ~/server_ai/yin.sh start; sleep 30
  if hidup; then bash ~/server_ai/yin.sh notif "Server Yin sempat mati, sudah dihidupkan lagi"
  else bash ~/server_ai/yin.sh notif "Server Yin MATI dan gagal dihidupkan"; fi
fi
if [ -n "$CLOUDFLARE_TUNNEL_NAME" ] && ! tmux has-session -t cf 2>/dev/null; then bash ~/server_ai/yin.sh start; fi
hidup && [ -n "$HEALTHCHECK_URL" ] && curl -fsS -m 10 "$HEALTHCHECK_URL" >/dev/null
find storage/2_sedang_diproses -name '*.json' -mmin +15 -exec mv {} storage/1_antrean_mentah/ \;
ls -1t storage/3_hasil_video/*.mp4 2>/dev/null | tail -n +6 | while IFS= read -r f; do rm -f -- "$f"; done
[ -f server.log ] && tail -n 500 server.log > log.tmp && cat log.tmp > server.log && rm log.tmp
)

c_backup() (
cd ~/server_ai || exit 1
F=$HOME/yin_$(date +%F).tar.gz
[ -e storage/otak_pengetahuan.db ] && python -c "import sqlite3; a=sqlite3.connect('storage/otak_pengetahuan.db'); b=sqlite3.connect('storage/otak_backup.db'); a.backup(b); b.close()"
ADA=""
for p in core web_app yin.sh storage/memori_ai.json storage/otak_backup.db storage/catatan_keuangan.csv; do [ -e "$p" ] && ADA="$ADA $p"; done
if tar --exclude=.env --exclude=__pycache__ -czf "$F" $ADA && rclone copy "$F" gdrive:yinyang_backup; then
  rclone delete --min-age 7d gdrive:yinyang_backup
else
  bash ~/server_ai/yin.sh notif "Backup harian Yin GAGAL"
fi
rm -f "$F" storage/otak_backup.db
)

c_restore() (
# Pakai: bash ~/server_ai/yin.sh restore            (backup terbaru)
#        bash ~/server_ai/yin.sh restore yin_YYYY-MM-DD.tar.gz
cd ~/server_ai || exit 1
N=${1:-$(rclone lsf gdrive:yinyang_backup | grep '^yin_.*gz$' | sort | tail -n 1)}
[ -n "$N" ] || { echo "Tidak ada backup"; exit 1; }
read -r -p "Timpa data dengan $N? (ketik YA) " J; [ "$J" = YA ] || exit 0
T=$(mktemp -d)
rclone copy "gdrive:yinyang_backup/$N" "$T" && tar -tzf "$T/$N" >/dev/null || { echo "Unduhan gagal/rusak"; rm -rf "$T"; exit 1; }
touch .restore; trap 'rm -f .restore; rm -rf "$T"' EXIT
tmux kill-session -t yin 2>/dev/null
tar -czf ~/sebelum_restore_$(date +%s).tar.gz core storage/*.json storage/*.db storage/*.csv 2>/dev/null
tar -xzf "$T/$N" -C ~/server_ai || { echo "Ekstrak gagal"; exit 1; }
if [ -f storage/otak_backup.db ]; then rm -f storage/otak_pengetahuan.db-*; mv storage/otak_backup.db storage/otak_pengetahuan.db; fi
chmod +x ~/server_ai/yin.sh ~/.termux/boot/*.sh 2>/dev/null || true
bash ~/server_ai/yin.sh start
echo "Restore selesai"
)

c_cek() (
cd ~/server_ai || exit 1
set -a; . storage/.env; set +a
cek() { if eval "$2" >/dev/null 2>&1; then echo "OK    $1"; else echo "GAGAL $1"; fi; }
cek "API key sudah diganti" '[ -n "$API_SECRET_KEY" ] && [[ $API_SECRET_KEY != GANTI* ]]'
cek "Server menjawab" 'curl -fsS -m 15 -H "X-API-Key: $API_SECRET_KEY" http://127.0.0.1:8000/api/status'
cek "Cron aktif" 'pgrep crond'
cek "Jadwal terpasang" 'crontab -l | grep -q backup_harian'
cek "Google Drive (rclone)" 'rclone lsd gdrive:'
cek "SSH aktif" 'pgrep sshd'
[ -n "$CLOUDFLARE_TUNNEL_NAME" ] && cek "Cloudflare Tunnel" 'tmux has-session -t cf'
)

c_notif() (
set -a; . ~/server_ai/storage/.env; set +a
[ -n "$NTFY_TOPIC" ] && curl -fsS -m 10 -d "$1" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null
)

case "$1" in
  install|start|rawat|backup|restore|cek|notif) c=c_$1; shift; $c "$@" ;;
  *) echo "Perintah: install start rawat backup restore cek notif"; exit 1 ;;
esac
