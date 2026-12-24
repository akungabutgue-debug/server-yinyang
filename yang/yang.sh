#!/data/data/com.termux/files/usr/bin/bash
# Pakai: bash yang.sh <perintah>

c_install() (
set -e
pkg update -y
pkg install -y python openssh rsync tmux git ollama curl termux-api
pip install requests python-dotenv
grep -q server_yang/core ~/.bashrc 2>/dev/null || echo 'export PYTHONPATH=$HOME/server_yang/core' >> ~/.bashrc
chmod 600 ~/server_yang/core/.env
chmod +x ~/server_yang/yang.sh ~/.termux/boot/*.sh 2>/dev/null || true
pkg clean
echo "Selesai. Isi .env, jalankan: bash ~/server_yang/yang.sh bangun, lalu: OLLAMA_HOST=<IP_TS>:11434 ollama pull qwen2.5:1.5b"
)

c_bangun() (
set -a; . ~/server_yang/core/.env; set +a
if ! bash ~/server_yang/yang.sh jaga cek; then echo "Tidak dibangunkan: HP panas atau suhu tidak terbaca (cek Termux:API)"; exit 1; fi
tmux has-session -t panas 2>/dev/null || tmux new -d -s panas "bash ~/server_yang/yang.sh jaga"
termux-wake-lock
tmux has-session -t ollama 2>/dev/null || tmux new -d -s ollama "while true; do OLLAMA_HOST=0.0.0.0:11434 OLLAMA_MAX_LOADED_MODELS=1 ollama serve; sleep 10; done"
sshd
pgrep -x crond >/dev/null || crond
sleep 5
tmux has-session -t worker 2>/dev/null || tmux new -d -s worker "while true; do PYTHONPATH=$HOME/server_yang/core python $HOME/server_yang/worker/worker.py; sleep 10; done"
tmux has-session -t tunnel 2>/dev/null || tmux new -d -s tunnel "while true; do ssh -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -R 11434:127.0.0.1:11434 -p 8022 $SAMSUNG_USER@$SAMSUNG_TS_IP 'while true; do echo ok; sleep 15; done'; sleep 5; done"
tmux has-session -t api_yang 2>/dev/null || tmux new -d -s api_yang "while true; do python $HOME/server_yang/core/api_yang.py; sleep 5; done"
echo "Yang bangun."
)

c_tidur() (
tmux kill-session -t worker 2>/dev/null
tmux kill-session -t ollama 2>/dev/null
pkill -f "ollama (serve|runner)"
termux-wake-unlock
tmux kill-session -t tunnel 2>/dev/null
tmux kill-session -t api_yang 2>/dev/null
echo "Yang tidur."
)

c_otomatis() (
# Bangun saat dicas, tidur saat charger dicabut
AUTO=0
while true; do
  P=$(timeout 20 termux-battery-status | grep '"plugged"')
  case "$P" in
    *UNPLUGGED*) if [ $AUTO = 1 ]; then bash ~/server_yang/yang.sh tidur; AUTO=0; fi ;;
    *PLUGGED*) if ! tmux has-session -t worker 2>/dev/null; then bash ~/server_yang/yang.sh bangun && AUTO=1; fi ;;
  esac
  sleep 60
done
)

c_jaga() (
# Hentikan AI bila suhu baterai tinggi. "cek" = periksa sekali.
set -a; . ~/server_yang/core/.env; set +a
BATAS=${SUHU_STOP:-42}; LANJUT=${SUHU_LANJUT:-38}
F=~/server_yang/.panas
GAGAL=0
notif() { [ -n "$NTFY_TOPIC" ] && curl -fsS -m 10 -d "$1" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null 2>&1; }
periksa() {
  T=$(timeout 20 termux-battery-status | sed -n 's/.*"temperature": *\([0-9]*\).*/\1/p')
  if [ -z "$T" ]; then GAGAL=$((GAGAL+1)); return 1; fi
  GAGAL=0
  if [ "$T" -ge "$BATAS" ]; then
    [ -e $F ] || notif "Infinix panas (${T} C), AI dihentikan"
    touch $F
  elif [ "$T" -le "$LANJUT" ] && [ -e $F ]; then
    rm -f $F; notif "Infinix sudah dingin (${T} C)"
  fi
  return 0
}
if [ "$1" = cek ]; then periksa || touch $F; [ ! -e $F ]; exit; fi
while true; do
  periksa
  if { [ -e $F ] || [ $GAGAL -ge 3 ]; } && tmux has-session -t ollama 2>/dev/null; then
    bash ~/server_yang/yang.sh tidur
  fi
  sleep 20
done
)

c_sync() (
set -a; . ~/server_yang/core/.env; set +a
cd ~/server_yang/temp_output || exit 1
[ -n "$(ls -A)" ] || exit 0
for IP in "$SAMSUNG_LAN_IP" "$SAMSUNG_TS_IP"; do
  S="ssh -p 8022 -o ConnectTimeout=5 -o BatchMode=yes"
  D="$SAMSUNG_USER@$IP:server_ai/storage"
  rsync -a --remove-source-files -e "$S" --include='*.mp4' --exclude='*' ./ "$D/3_hasil_video/" &&
  rsync -a --remove-source-files -e "$S" --exclude='*.mp4' ./ "$D/brankas_dari_yang/" && exit 0
done
exit 1
)

c_cek() (
set -a; . ~/server_yang/core/.env; set +a
cek() { if eval "$2" >/dev/null 2>&1; then echo "OK    $1"; else echo "GAGAL $1"; fi; }
cek "Model Ollama terunduh" 'curl -fsS -m 10 http://127.0.0.1:11434/api/tags | grep -qF "$OLLAMA_MODEL"'
cek "Worker berjalan" 'tmux has-session -t worker'
cek "Samsung menerima API key" 'curl -fsS -m 15 -H "X-API-Key: $API_SECRET_KEY" http://$SAMSUNG_TS_IP:8000/api/status'
cek "SSH tanpa kata sandi" 'ssh -p 8022 -o BatchMode=yes -o ConnectTimeout=8 $SAMSUNG_USER@$SAMSUNG_TS_IP true'
)

c_buat() (
[[ "$1" =~ ^[A-Za-z0-9_-]{1,40}$ ]] || { echo "Pakai: bash ~/server_yang/yang.sh buat <nama>"; exit 1; }
D=~/server_yang/projects/$1
[ -e "$D" ] && { echo "Sudah ada"; exit 1; }
mkdir -p "$D"
cat > "$D/main.py" <<'PY'
import json, sys, uuid
from pathlib import Path
from ai_helper import tanya_ai
data = json.load(open(sys.argv[1]))["data"]
out = Path.home()/"server_yang/temp_output"/f"{uuid.uuid4().hex}.txt"
out.write_text(tanya_ai(data.get("topik", "")))
PY
echo "Dibuat: $D/main.py"
)

c_apk() (
cd "${1:?Pakai: bash ~/server_yang/yang.sh apk <folder_repo_kivy> [pesan]}" || exit 1
git add . && git commit -m "${2:-update}" && git push
)

case "$1" in
  install|bangun|tidur|otomatis|jaga|sync|cek|buat|apk) c=c_$1; shift; $c "$@" ;;
  *) echo "Perintah: install bangun tidur otomatis jaga sync cek buat apk"; exit 1 ;;
esac
