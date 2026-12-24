import os, re, json, uuid, time, threading, subprocess, requests
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path.home() / "server_yang/core/.env")

API_KEY = os.getenv("API_SECRET_KEY", "")
MODEL = os.getenv("OLLAMA_MODEL", "gemma2:2b")
SAMSUNG_IP = os.getenv("SAMSUNG_TS_IP", "100.75.8.123")
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()
TG_FIN_TOKEN = os.getenv("TELEGRAM_FINANCE_TOKEN", "").strip()
TG_FIN_CHAT = str(os.getenv("TELEGRAM_FINANCE_CHAT_ID", "")).strip() or TG_CHAT
LOCAL_OLLAMA = "http://" + "127.0.0.1" + ":11434"

BASE_DIR = Path.home() / "server_yang"
PROJECTS_DIR = BASE_DIR / "projects"
TEMP_OUT = BASE_DIR / "temp_output"
JADWAL_FILE = BASE_DIR / "core/jadwal.json"

PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
TEMP_OUT.mkdir(parents=True, exist_ok=True)

def kirim_telegram(teks: str, chat_id: str = "", mode: str = "utama"):
    if mode == "keuangan" and TG_FIN_TOKEN:
        token, target = TG_FIN_TOKEN, chat_id or TG_FIN_CHAT
    else:
        token, target = TG_TOKEN, chat_id or TG_CHAT
    if token and target:
        try:
            url = "https://" + "api.telegram.org/bot" + token + "/sendMessage"
            requests.post(url, json={"chat_id": target, "text": teks}, timeout=10)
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

def muat_jadwal() -> list:
    if JADWAL_FILE.exists():
        try:
            return json.loads(JADWAL_FILE.read_text())
        except Exception:
            return []
    return []

def simpan_jadwal(daftar: list):
    JADWAL_FILE.write_text(json.dumps(daftar, indent=2, ensure_ascii=False))

def tambah_jadwal_suara(teks: str) -> str:
    m = re.search(r"jam\s*(\d{1,2})(?:[:.](\d{2}))?", teks.lower())
    sekarang = datetime.now()
    if m:
        jam, menit = int(m.group(1)), int(m.group(2) or 0)
        target = sekarang.replace(hour=jam, minute=menit, second=0, microsecond=0)
        if "besok" in teks.lower() or target <= sekarang:
            target += timedelta(days=1)
        waktu_str = target.strftime("%Y-%m-%d %H:%M")
        label_waktu = target.strftime("%d/%m jam %H:%M")
    else:
        target = sekarang + timedelta(hours=1)
        waktu_str = target.strftime("%Y-%m-%d %H:%M")
        label_waktu = f"1 jam lagi ({target.strftime('%H:%M')})"

    acara = re.sub(r"^(buat\s+|tambah\s+)?jadwal\s*", "", teks, flags=re.IGNORECASE).strip()
    daftar = muat_jadwal()
    daftar.append({"id": uuid.uuid4().hex[:6], "waktu": waktu_str, "acara": acara, "selesai": False})
    simpan_jadwal(daftar)
    threading.Thread(target=lapor_ke_samsung, args=("JADWAL", f"{waktu_str} - {acara}"), daemon=True).start()
    return f"Jadwal baru tercatat ({label_waktu}): {acara}"

def cek_jadwal_suara() -> str:
    daftar = [j for j in muat_jadwal() if not j.get("selesai")]
    if not daftar:
        return "Saat ini belum ada jadwal aktif yang tersimpan."
    daftar.sort(key=lambda x: x["waktu"])
    ringkas = [f"- {j['waktu']} : {j['acara']}" for j in daftar[:8]]
    return "Daftar Jadwal Aktif:\n" + "\n".join(ringkas)

def cek_repo_suara() -> str:
    repos = [g.parent.name for g in Path.home().glob("*/*/.git")] + [g.parent.name for g in Path.home().glob("*/.git")]
    proyek = [d.name for d in PROJECTS_DIR.iterdir() if d.is_dir()]
    return f"Repositori Git: {', '.join(repos) or 'belum ada'}.\nProyek AI Coding: {', '.join(proyek) or 'belum ada'}."

def worker_ai_coding(nama_proyek: str, deskripsi: str, chat_id: str = ""):
    folder = PROJECTS_DIR / nama_proyek
    folder.mkdir(parents=True, exist_ok=True)
    lapor_ke_samsung("PROYEK_MULAI", f"Membuat proyek {nama_proyek}: {deskripsi}")
    prompt_coding = f"Buatkan kode Python lengkap dan siap jalan untuk proyek '{nama_proyek}': {deskripsi}. Berikan HANYA kode Python."
    try:
        r = requests.post(f"{LOCAL_OLLAMA}/api/chat", json={"model": MODEL, "messages": [{"role": "user", "content": prompt_coding}], "stream": False}, timeout=90)
        kode = r.json()["message"]["content"].strip()
        fence = chr(96) * 3
        kode = re.sub(rf"^{fence}[a-zA-Z]*\n|{fence}$", "", kode, flags=re.MULTILINE)
    except Exception as e:
        kode = f"# Gagal: {e}\nprint('Proyek {nama_proyek}')\n"

    file_kode = folder / "main.py"
    file_kode.write_text(kode)
    ringkasan = f"Proyek '{nama_proyek}' selesai dibuat di {file_kode} ({len(kode.splitlines())} baris kode)."
    lapor_ke_samsung("PROYEK_SELESAI", ringkasan)
    kirim_telegram(f"Laporan Worker Yang:\n{ringkasan}\n\nIsi kode:\n{kode[:2500]}", chat_id)

KAS_FILE = BASE_DIR / "core/kas.json"

def olah_transaksi_kas(teks: str):
    data_kas = {"saldo": 0, "riwayat": []}
    if KAS_FILE.exists():
        try:
            data_kas = json.loads(KAS_FILE.read_text())
        except Exception:
            pass
    t = teks.lower().replace(".", "").replace(",", "")
    m = re.search(r"(?:rp\s*)?(\d+)\s*(rb|ribu|k|jt|juta)?", t)
    nominal = 0
    if m:
        angka = int(m.group(1))
        sat = m.group(2) or ""
        nominal = angka * 1000 if sat in ("rb", "ribu", "k") else (angka * 1000000 if sat in ("jt", "juta") else angka)
    saldo_lama = data_kas.get("saldo", 0)
    if any(k in t for k in ("saldo ada", "set saldo", "saldo awal", "total saldo")):
        jenis, saldo_baru = "SET_SALDO", nominal
        ket = f"Saldo diatur menjadi Rp{saldo_baru:,}".replace(",", ".")
    elif any(k in t for k in ("keluar", "pengeluaran", "beli", "bayar", "transfer ke", "tarik")):
        jenis, saldo_baru = "KELUAR", saldo_lama - nominal
        ket = f"Sudah keluar Rp{nominal:,}".replace(",", ".")
    else:
        jenis, saldo_baru = "MASUK", saldo_lama + nominal
        ket = f"Sudah masuk Rp{nominal:,}".replace(",", ".")
    saldo_fmt = f"Rp{saldo_baru:,}".replace(",", ".")
    if nominal > 0 or jenis == "SET_SALDO":
        data_kas["saldo"] = saldo_baru
        data_kas["riwayat"].append({"waktu": datetime.now().strftime("%Y-%m-%d %H:%M"), "jenis": jenis, "nominal": nominal, "catatan": teks, "saldo": saldo_baru})
        KAS_FILE.write_text(json.dumps(data_kas, indent=2, ensure_ascii=False))
        suara = f"{ket}, total saldo {saldo_fmt}."
    else:
        suara = f"Total saldo saat ini {saldo_fmt}."
    laporan = f"Laporan Keuangan\nKeterangan: {teks}\nStatus: {ket}\nTotal Saldo: {saldo_fmt}"
    return suara, laporan

def _parse_dan_kirim_kas_samsung(teks: str):
    t = teks.lower()
    jenis = "KELUAR" if any(k in t for k in ("keluar", "beli", "bayar", "rugi", "pengeluaran", "transfer", "kurang", "kurangi", "keluarkan")) else "MASUK"
    m = re.search(r"(\d+[\d.,]*)\s*(jt|juta|rb|ribu|k)?", t)
    nominal = 0
    if m:
        angka_str = m.group(1).replace(".", "").replace(",", ".")
        try:
            val = float(angka_str)
            satuan = m.group(2) or ""
            if satuan in ("jt", "juta"):
                val *= 1_000_000
            elif satuan in ("rb", "ribu", "k"):
                val *= 1_000
            nominal = int(val)
        except Exception:
            nominal = 0

    env = {}
    env_path = Path("/data/data/com.termux/files/home/server_yang/core/.env")
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")

    ip_samsung = env.get("SAMSUNG_TS_IP", "100.75.8.123")
    key_samsung = env.get("API_SECRET_KEY", "yinyang123")

    try:
        r = requests.post(
            f"http://{ip_samsung}:8000/api/keuangan",
            headers={"X-API-Key": key_samsung, "Content-Type": "application/json"},
            json={
                "jenis": jenis,
                "nominal": nominal,
                "sumber_app": "Asisten Yang",
                "keterangan": teks
            },
            timeout=8
        )
        print("KIRIM_KAS_SAMSUNG:", r.status_code, r.text, flush=True)
    except Exception as e:
        print("GAGAL_KIRIM_KAS_SAMSUNG:", e, flush=True)

def proses_perintah(teks: str, sumber: str = "suara", chat_id: str = "") -> str:
    teks = teks.strip()
    teks_kecil = teks.lower()

    # 1. PRIORITAS UTAMA (INSTAN): Keuangan diproses paling awal tanpa menyentuh AI
    kata_keuangan = ("keuangan", "laporan kas", "catat kas", "kas ", "pemasukan", "pengeluaran", "saldo", "omzet", "modal", "laba", "rugi", "uang ", "duit ", "masuk", "keluar", "beli ", "bayar ", "terima ", "transfer ", "tambah ", "kurang ", "kurangi ", "masukkan ", "keluarkan ")
    if any(k in teks_kecil for k in kata_keuangan):
        suara_balasan, _ = olah_transaksi_kas(teks)
        threading.Thread(target=_parse_dan_kirim_kas_samsung, args=(teks,), daemon=True).start()
        return suara_balasan

    # 2. Perintah cepat lainnya
    if any(k in teks_kecil for k in ("cek repo", "cek repository", "lihat repo", "cek proyek", "daftar proyek")):
        hasil = cek_repo_suara()
        if sumber == "suara":
            threading.Thread(target=kirim_telegram, args=(hasil, chat_id), daemon=True).start()
        return hasil

    if any(k in teks_kecil for k in ("cek jadwal", "lihat jadwal", "daftar jadwal")):
        hasil = cek_jadwal_suara()
        if sumber == "suara":
            threading.Thread(target=kirim_telegram, args=(hasil, chat_id), daemon=True).start()
        return hasil

    if teks_kecil.startswith(("jadwal ", "tambah jadwal", "buat jadwal", "ingatkan ")):
        hasil = tambah_jadwal_suara(teks)
        if sumber == "suara":
            threading.Thread(target=kirim_telegram, args=(hasil, chat_id), daemon=True).start()
        return hasil

    if any(k in teks_kecil for k in ("buat proyek", "buatkan proyek", "bikin proyek", "coding ")):
        nama = re.sub(r"[^a-z0-9_]", "_", teks_kecil.split("proyek")[-1].strip())[:30].strip("_") or "proyek_baru"
        threading.Thread(target=worker_ai_coding, args=(nama, teks, chat_id), daemon=True).start()
        pesan_mulai = f"AI Coding mulai membuat proyek {nama}. Laporan dikirim ke Telegram setelah selesai."
        if sumber == "suara":
            threading.Thread(target=kirim_telegram, args=(pesan_mulai, chat_id), daemon=True).start()
        return pesan_mulai

    if teks_kecil.startswith(("ingat ", "catat ", "simpan ")):
        threading.Thread(target=lapor_ke_samsung, args=("CATATAN", teks), daemon=True).start()
        hasil = f"Tersimpan di Brankas Yin: {teks}"
        if sumber == "suara":
            threading.Thread(target=kirim_telegram, args=(hasil, chat_id), daemon=True).start()
        return hasil

    # 3. AI Ollama Dipercepat (Jawaban singkat maks 65 token & model ditahan terus di RAM)
    prompt_sistem = "Kamu adalah Asisten Yinyang. Jawab dalam bahasa Indonesia sehari-hari yang ramah, cerdas, dan sangat singkat (maksimal 2 kalimat)."
    try:
        r = requests.post(
            f"{LOCAL_OLLAMA}/api/chat",
            json={
                "model": MODEL,
                "messages": [
                    {"role": "system", "content": prompt_sistem},
                    {"role": "user", "content": teks}
                ],
                "stream": False,
                "keep_alive": -1,
                "options": {
                    "num_predict": 65,
                    "temperature": 0.5
                }
            },
            timeout=25
        )
        jawaban = r.json()["message"]["content"].strip()
        if sumber == "suara":
            threading.Thread(target=kirim_telegram, args=(f"Perintah: {teks}\n\nJawaban:\n{jawaban}", chat_id), daemon=True).start()
        return jawaban
    except Exception:
        return "Model AI sedang bersiap, silakan ulangi pesan Anda."

def loop_telegram_bot(token: str, allowed_chat: str, mode: str = "utama"):
    if not token:
        return
    api_url = "https://" + "api.telegram.org/bot" + token
    offset = 0
    while True:
        try:
            r = requests.get(f"{api_url}/getUpdates", params={"timeout": 25, "offset": offset}, timeout=30)
            for upd in r.json().get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message", {})
                cid = str(msg.get("chat", {}).get("id", ""))
                teks = msg.get("text", "")
                if not teks or (allowed_chat and cid != allowed_chat):
                    continue
                teks_proses = f"keuangan: {teks}" if (mode == "keuangan" and not any(k in teks.lower() for k in ("keuangan", "kas", "saldo", "pemasukan", "pengeluaran", "masuk", "keluar"))) else teks
                balasan = proses_perintah(teks_proses, sumber="telegram", chat_id=cid)
                if mode != "keuangan":
                    kirim_telegram(balasan, cid, mode)
        except Exception:
            time.sleep(5)

def loop_pengingat():
    while True:
        try:
            sekarang_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            daftar = muat_jadwal()
            berubah = False
            for item in daftar:
                if not item.get("selesai") and item["waktu"] <= sekarang_str:
                    item["selesai"] = True
                    berubah = True
                    pesan = f"Pengingat Jadwal ({item['waktu']}): {item['acara']}"
                    kirim_telegram(pesan)
                    subprocess.Popen(["termux-tts-speak", pesan])
            if berubah:
                simpan_jadwal(daftar)
        except Exception:
            pass
        time.sleep(20)

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path not in ("/api/chat_plain", "/api/keuangan"):
            self.send_response(404); self.end_headers(); return
        if API_KEY and self.headers.get("X-API-Key", "") != API_KEY:
            self.send_response(401); self.end_headers(); return

        panjang = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(panjang).decode("utf-8")
        try:
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {"pesan": raw}

        if self.path == "/api/keuangan":
            teks = data.get("pesan") or f"{data.get('aplikasi', data.get('app', 'Notifikasi'))}: {data.get('judul', data.get('title', ''))} - {data.get('isi', data.get('text', raw))}"
            teks = f"catat kas dari {teks.strip()}"
        else:
            teks = str(data.get("pesan", "")).strip()

        balasan = proses_perintah(teks, sumber="suara")
        body = balasan.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass

if __name__ == "__main__":
    threading.Thread(target=loop_pengingat, daemon=True).start()
    threading.Thread(target=loop_telegram_bot, args=(TG_TOKEN, TG_CHAT, "utama"), daemon=True).start()
    threading.Thread(target=loop_telegram_bot, args=(TG_FIN_TOKEN, TG_FIN_CHAT, "keuangan"), daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
