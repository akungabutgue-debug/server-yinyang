import json, os, re, socket, requests
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).with_name(".env"))
env = os.getenv

def tanya_ai(prompt, as_json=False):
    pesan = [{"role": "user", "content": prompt + ("\nBalas hanya JSON valid." if as_json else "")}]
    teks = None
    try:
        r = requests.post(f"http://{env('INFINIX_TS_IP')}:11434/api/chat",
                          json={"model": env("OLLAMA_MODEL"), "messages": pesan, "stream": False}, timeout=300)
        r.raise_for_status(); teks = r.json()["message"]["content"]
    except (requests.RequestException, KeyError, ValueError):
        if not env("CLOUD_API_KEY"): raise
        r = requests.post(env("CLOUD_API_URL"), headers={"Authorization": "Bearer "+env("CLOUD_API_KEY")},
                          json={"model": env("CLOUD_MODEL"), "messages": pesan}, timeout=90)
        r.raise_for_status(); teks = r.json()["choices"][0]["message"]["content"]
    return json.loads(re.sub(r"^```(json)?|```$", "", teks.strip()).strip()) if as_json else teks

def url_samsung():
    for ip in (env("SAMSUNG_LAN_IP"), env("SAMSUNG_TS_IP")):
        try:
            with socket.create_connection((ip, 8000), timeout=0.5): return f"http://{ip}:8000"
        except OSError: pass
    raise ConnectionError("Samsung tidak terjangkau")

def master(path, data=None, params=None):
    r = requests.request("POST" if data is not None else "GET", url_samsung()+path, json=data, params=params,
                         headers={"X-API-Key": env("API_SECRET_KEY")}, timeout=30)
    r.raise_for_status(); return r.json()
