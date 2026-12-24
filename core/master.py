import hmac, json, os, re, threading, time, uuid
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
import otak
from otak import BASE, CORE, STORE, env, status_yang

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
gagal = {}
MENTAH, PROSES, VIDEO = STORE/"1_antrean_mentah", STORE/"2_sedang_diproses", STORE/"3_hasil_video"

def auth(r: Request):
    ip = r.client.host
    if ip == "127.0.0.1": ip = r.headers.get("cf-connecting-ip", ip)
    n, sampai = gagal.get(ip, (0, 0))
    if time.time() < sampai: raise HTTPException(429, "Diblokir 5 menit")
    kunci = env("API_SECRET_KEY")
    if not kunci or kunci.startswith("GANTI") or not hmac.compare_digest(r.headers.get("x-api-key", "").encode(), kunci.encode()):
        n += 1; gagal[ip] = (0, time.time()+300) if n >= 5 else (n, 0)
        raise HTTPException(401, "Kunci salah")
    gagal.pop(ip, None)

kunci = [Depends(auth)]
class Chat(BaseModel): pesan: str = Field(max_length=4000)
class Belajar(BaseModel): judul: str; isi: str; sumber: str = "web"
class Kas(BaseModel): jenis: str = Field(pattern="^(MASUK|KELUAR)$"); nominal: float = Field(gt=0); sumber_app: str = ""; keterangan: str = ""
class Tugas(BaseModel): tipe_tugas: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$"); data: dict = {}
class Selesai(BaseModel): id: str = Field(pattern="^[0-9a-f]{32}$"); sukses: bool
class Proyek(BaseModel): proyek: list[str]

@app.get("/")
def web(): return FileResponse(BASE/"web_app/index.html")
@app.get("/manifest.json")
def manifest(): return FileResponse(BASE/"web_app/manifest.json")

@app.get("/api/status", dependencies=kunci)
def status():
    f = CORE/"nodes.json"
    return {"server_yin": "ONLINE (Samsung A20)", "server_yang": status_yang(),
            "antrean": len(list(MENTAH.glob("*.json"))), "proyek": json.loads(f.read_text()) if f.exists() else []}
@app.post("/api/chat", dependencies=kunci)
def chat(c: Chat): return {"jawaban": otak.jawab(c.pesan)}
@app.post("/api/chat_plain", dependencies=kunci, response_class=PlainTextResponse)
def chat_plain(c: Chat): return otak.jawab(c.pesan)
@app.post("/api/belajar", dependencies=kunci)
def belajar(b: Belajar): otak.simpan(b.judul, b.isi, b.sumber); return {"ok": True}
@app.get("/api/keuangan", dependencies=kunci)
def kas(): return otak.baca_kas()
@app.post("/api/keuangan", dependencies=kunci)
def kas_baru(k: Kas):
    otak.tambah_kas([datetime.now().isoformat(timespec="seconds"), k.jenis, k.nominal, k.sumber_app, k.keterangan]); return {"ok": True}
@app.post("/api/register_projects", dependencies=kunci)
def daftar(p: Proyek): (CORE/"nodes.json").write_text(json.dumps(p.proyek)); return {"ok": True}

@app.post("/queue/tambah", dependencies=kunci)
def tambah(t: Tugas):
    i = uuid.uuid4().hex
    tmp = MENTAH/f"{i}.tmp"; tmp.write_text(json.dumps({"id": i, **t.model_dump()})); tmp.rename(MENTAH/f"{i}.json")
    return {"id": i}
@app.get("/queue/ambil", dependencies=kunci)
def ambil(tipe: str):
    daftar_tipe = tipe.split(",")
    for f in sorted(MENTAH.glob("*.json"), key=lambda p: p.stat().st_mtime):
        t = json.loads(f.read_text())
        if t["tipe_tugas"] in daftar_tipe:
            os.utime(f); f.rename(PROSES/f.name); return t
    return {}
@app.post("/queue/selesai", dependencies=kunci)
def selesai(s: Selesai):
    f = PROSES/f"{s.id}.json"
    if f.exists():
        if s.sukses: f.unlink()
        else: f.rename(STORE/"gagal"/f.name)
    return {"ok": True}

@app.get("/icon-{n}.png")
def ikon(n: int):
    if n not in (192, 512): raise HTTPException(404)
    return FileResponse(BASE/f"web_app/icon-{n}.png")

jawaban = {}
@app.post("/api/chat_async", dependencies=kunci)
def chat_async(c: Chat):
    i = uuid.uuid4().hex
    while len(jawaban) >= 20: jawaban.pop(next(iter(jawaban)))
    jawaban[i] = None
    def kerja():
        try: hasil = otak.jawab(c.pesan)
        except Exception: hasil = "Terjadi kesalahan di server."
        jawaban[i] = hasil
    threading.Thread(target=kerja, daemon=True).start()
    return {"id": i}
@app.get("/api/chat_hasil/{i}", dependencies=kunci)
def chat_hasil(i: str):
    if i not in jawaban: raise HTTPException(404, "Tidak ditemukan")
    return {"jawaban": jawaban[i]}

FOLDER = {"brankas": STORE/"brankas_dari_yang", "video": VIDEO}
@app.get("/api/berkas", dependencies=kunci)
def berkas():
    d = {k: sorted(f.name for f in v.iterdir() if f.is_file()) for k, v in FOLDER.items()}
    return {**d, "gagal": len(list((STORE/"gagal").glob("*.json")))}
@app.get("/api/unduh/{folder}/{nama}", dependencies=kunci)
def unduh(folder: str, nama: str):
    if folder not in FOLDER: raise HTTPException(404)
    f = FOLDER[folder]/os.path.basename(nama)
    if not f.is_file(): raise HTTPException(404)
    return FileResponse(f, filename=f.name)
@app.post("/queue/ulang_gagal", dependencies=kunci)
def ulang():
    n = 0
    for f in (STORE/"gagal").glob("*.json"): f.rename(MENTAH/f.name); n += 1
    return {"diulang": n}
