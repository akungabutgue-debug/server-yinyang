import json, os, subprocess, sys, tempfile, time
import requests
from pathlib import Path
from ai_helper import master
ROOT = Path(__file__).resolve().parent.parent
sinkron_terakhir, gagal_sinkron = 0, False

def notif(pesan):
    topik = os.getenv("NTFY_TOPIC")
    if topik:
        try: requests.post("https://ntfy.sh/" + topik, data=pesan.encode(), timeout=10)
        except requests.RequestException: pass

def sinkron():
    global sinkron_terakhir, gagal_sinkron
    sinkron_terakhir = time.time()
    gagal = subprocess.run(["bash", str(ROOT/"yang.sh"), "sync"]).returncode != 0
    if gagal and not gagal_sinkron: notif("Sinkronisasi Yang ke Yin gagal, akan dicoba lagi")
    gagal_sinkron = gagal

while True:
    if time.time() - sinkron_terakhir > 300: sinkron()
    try:
        aktif = [d.name for d in (ROOT/"projects").iterdir() if (d/"main.py").exists() and not (d/".nonaktif").exists()]
        master("/api/register_projects", {"proyek": aktif})
        t = master("/queue/ambil", params={"tipe": ",".join(aktif)}) if aktif else {}
        if t:
            with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
                json.dump(t, f); f.flush()
                try: ok = subprocess.run([sys.executable, "main.py", f.name], cwd=ROOT/"projects"/t["tipe_tugas"], timeout=840).returncode == 0
                except subprocess.TimeoutExpired: ok = False
            master("/queue/selesai", {"id": t["id"], "sukses": ok})
            if not ok: notif("Sebuah tugas di Yang gagal")
            sinkron()
            continue
    except Exception as e:
        print("worker:", e)
    time.sleep(15)
