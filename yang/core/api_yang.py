import os, re, json, uuid, threading, subprocess, requests
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path.home() / "server_yang/core/.env")

API_KEY = os.getenv("API_SECRET_KEY", "")
MODEL = os.getenv("OLLAMA_MODEL", "gemma2:2b")
SAMSUNG_IP = os.getenv("SAMSUNG_TS_IP", "100.75.8.123")
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = os.getenv("TELEGRAM_CHAT_ID", "")
LOCAL_OLLAMA = "http://" + "127.0.0.1" + ":11434"

PROJECTS_DIR = Path.home() / "server_yang/projects"
TEMP_OUT = Path.home() / "server_yang/temp_output"
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
TEMP_OUT.mkdir(parents=True, exist_ok=True)

def kirim_telegram(teks: str):
    if TG_TOKEN and TG_CHAT:
        try:
            requests.post(
                "https://" + "api.telegram.org/bot" + TG_TOKEN + "/sendMessage",
                json={"chat_id": TG_CHAT, "text": teks},
                timeout=10
            )
        except Exception:
            pass

def lapor_ke_samsung(jenis: str, isi: str):
    try:
        requests.post(
            f"http://{SAMSUNG_IP}:8000/api/chat_plain",
            headers={"X-API-Key": API_KEY, "Content-Type": "application/json"},
            json={"pesan": f"catat [{jenis}] {isi}"},
            timeout=8
        )
    except Exception:
        (TEMP_OUT / f"laporan_{uuid.uuid4().hex[:6]}.txt").write_text(f"[{jenis}] {isi}")

def worker_ai_coding(nama_proyek: str, deskripsi: str):
    folder = PROJECTS_DIR / nama_proyek
    folder.mkdir(parents=True, exist_ok=True)
    lapor_ke_samsung("PROYEK_MULAI", f"Membuat proyek {nama_proyek}: {deskripsi}")

    prompt_coding = (
        f"Kamu adalah AI Coding ahli Python. Buatkan kode Python lengkap, bersih, dan siap jalan "
        f"untuk proyek '{nama_proyek}' dengan kebutuhan: {deskripsi}. "
        f"Berikan HANYA kode Python tanpa penjelasan panjang."
    )
    try:
        r = requests.post(
            f"{LOCAL_OLLAMA}/api/chat",
            json={"model": MODEL, "messages": [{"role": "user", "content": prompt_coding}], "stream": False},
            timeout=90
        )
        kode = r.json()["message"]["content"]
        kode = re.sub(r"^```[a-zA-Z]*\n|```$", "", kode.strip(), flags=re.MULTILINE)
    except Exception as e:
        kode = f"# Gagal generate otomatis: {e}\nprint('Proyek {nama_proyek}')\n"

    file_kode = folder / "main.py"
    file_kode.write_text(kode)

    ringkasan = f"Proyek '{nama_proyek}' selesai dibuat di {file_kode} ({len(kode.splitlines())} baris kode)."
    lapor_ke_samsung("PROYEK_SELESAI", ringkasan)
    kirim_telegram(f"✅ Laporan Worker Yang:\n{ringkasan}\n\nTersimpan & disinkronkan ke brankas Yin.")
    subprocess.Popen(["termux-tts-speak", f"Laporan selesai. {ringkasan}"])

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/api/chat_plain":
            self.send_response(404); self.end_headers(); return
        if API_KEY and self.headers.get("X-API-Key", "") != API_KEY:
            self.send_response(401); self.end_headers(); return

        panjang = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(panjang).decode("utf-8"))
        teks = data.get("pesan", "").strip()
        teks_kecil = teks.lower()

        if any(k in teks_kecil for k in ("buat proyek", "buatkan proyek", "bikin proyek", "coding ")):
            nama = re.sub(r"[^a-z0-9_]", "_", teks_kecil.split("proyek")[-1].strip())[:30].strip("_") or "proyek_baru"
            threading.Thread(target=worker_ai_coding, args=(nama, teks), daemon=True).start()
            balasan = f"Siap! Otak Samsung sudah mencatat jadwalnya dan AI Coding di Infinix sedang membuat proyek {nama}. Laporan akan dikirim ke Telegram dan dibacakan setelah selesai."
        elif teks_kecil.startswith(("ingat ", "catat ", "simpan ", "kas ")):
            threading.Thread(target=lapor_ke_samsung, args=("CATATAN", teks), daemon=True).start()
            threading.Thread(target=kirim_telegram, args=(f"📝 Tersimpan di Brankas Yin: {teks}",), daemon=True).start()
            balasan = "Siap, sudah dicatat ke brankas Samsung dan dikirim ke Telegram."
        else:
            prompt_sistem = "Kamu adalah Asisten Yinyang di HP Infinix. Jawab dalam bahasa Indonesia sehari-hari yang ramah, cerdas, dan singkat (maksimal 2-3 kalimat)."
            try:
                r = requests.post(
                    f"{LOCAL_OLLAMA}/api/chat",
                    json={"model": MODEL, "messages": [{"role": "system", "content": prompt_sistem}, {"role": "user", "content": teks}], "stream": False},
                    timeout=30
                )
                balasan = r.json()["message"]["content"]
            except Exception:
                balasan = "Model AI di Infinix sedang bersiap, silakan ulangi pertanyaan Anda."

        body = balasan.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
