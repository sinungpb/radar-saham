"""Mengunci isi web app dengan username dan password.

GitHub Pages tidak bisa memeriksa password di server, jadi datanya dienkripsi (AES-256-GCM) sebelum diterbitkan dan
baru dibuka di HP atau laptop pemakai. Tanpa password, yang terlihat hanya data acak."""
import base64
import gzip
import json
import os
import secrets
import shutil
import unicodedata

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PUTARAN = 600_000
CEK = b"radar-saham"
MIN_PASSWORD = 12


def kredensial(akhiran=""):
    """(username, password) dari GitHub Secrets, atau None bila tidak dikunci."""
    u, p = (os.environ.get(k, "").strip() for k in ("WEB_USERNAME" + akhiran, "WEB_PASSWORD" + akhiran))
    if akhiran and p and not u:
        u = os.environ.get("WEB_USERNAME", "").strip()
    if not u and not p:
        return None
    if not u or not p:
        raise RuntimeError("WEB_USERNAME dan WEB_PASSWORD harus diisi dua-duanya")
    if not akhiran and len(p) < MIN_PASSWORD:
        raise RuntimeError(f"WEB_PASSWORD minimal {MIN_PASSWORD} huruf, karena siapa pun bisa mencoba menebaknya")
    return u, p


def turunkan(kred, garam, putaran=PUTARAN):
    rahasia = unicodedata.normalize("NFKC", kred[0].lower() + "\n" + kred[1]).encode()
    return PBKDF2HMAC(hashes.SHA256(), 32, garam, putaran).derive(rahasia)


def _segel(kunci, isi, nama):
    iv = secrets.token_bytes(12)
    return iv + AESGCM(kunci).encrypt(iv, isi, nama.encode())


def _lepas(kunci, isi, nama):
    return AESGCM(kunci).decrypt(isi[:12], isi[12:], nama.encode())


def _coba(kepala, kred):
    """Kunci bila username dan password cocok, selain itu None."""
    k = turunkan(kred, base64.b64decode(kepala["garam"]), kepala["putaran"])
    try:
        return k if _lepas(k, base64.b64decode(kepala["cek"]), "cek") == CEK else None
    except InvalidTag:
        return None


def buka(web, kerja, kred, kred_lama=None):
    """Menyiapkan data dari hasil sebelumnya di folder kerja, yang tidak pernah diterbitkan atau disimpan ke repository."""
    shutil.rmtree(kerja, ignore_errors=True)
    kerja.mkdir(parents=True)
    kepala = web / "data" / "kunci.json"
    if not kepala.exists():
        for p in (web / "data").glob("*.json"):
            shutil.copy(p, kerja / p.name)
        return
    isi = json.loads(kepala.read_text("utf-8"))
    k = next((k for c in (kred, kred_lama) if c and (k := _coba(isi, c))), None)
    if k is None:
        # Password diganti tanpa mengisi yang lama. Simpan berkasnya supaya catatan simulasi masih bisa diselamatkan.
        print("::warning title=Password::Data lama tidak bisa dibuka dengan password ini. Catatan simulasi dimulai dari awal; "
              "yang lama disimpan di web/data/lama.")
        lama = web / "data" / "lama"
        lama.mkdir(exist_ok=True)
        for p in (web / "data").glob("*.*"):
            if p.is_file():
                shutil.move(str(p), lama / p.name)
        return
    for p in (web / "data").glob("*.kunci"):
        (kerja / f"{p.stem}.json").write_bytes(gzip.decompress(_lepas(k, p.read_bytes(), p.stem)))


def terbitkan(web, kerja, kred):
    """Memindahkan hasil ke folder web: terenkripsi bila dikunci, apa adanya bila tidak."""
    data, kepala = web / "data", web / "data" / "kunci.json"
    data.mkdir(parents=True, exist_ok=True)
    garam = k = None
    if kred and kepala.exists():
        # Garam dipertahankan selama password sama, supaya perangkat yang sudah masuk tidak perlu masuk lagi tiap hari.
        lama = json.loads(kepala.read_text("utf-8"))
        k = _coba(lama, kred)
        garam = base64.b64decode(lama["garam"]) if k else None
    for d in (data, web / "grafik"):
        for p in [*d.glob("*.json"), *d.glob("*.kunci")]:
            p.unlink()
    sumber = [(p, data) for p in sorted(kerja.glob("*.json"))] + [(p, web / "grafik") for p in sorted((kerja / "grafik").glob("*.json"))]
    (web / "grafik").mkdir(exist_ok=True)
    if not kred:
        for p, tujuan in sumber:
            shutil.copy(p, tujuan / p.name)
        return
    if k is None:
        garam = secrets.token_bytes(16)
        k = turunkan(kred, garam, PUTARAN)
    b64 = lambda x: base64.b64encode(x).decode()
    for p, tujuan in sumber:
        nama = p.stem if tujuan == data else "grafik/" + p.stem
        (tujuan / f"{p.stem}.kunci").write_bytes(_segel(k, gzip.compress(p.read_bytes(), 6), nama))
    kepala.write_text(json.dumps({"garam": b64(garam), "putaran": PUTARAN, "cek": b64(_segel(k, CEK, "cek"))}), "utf-8")
