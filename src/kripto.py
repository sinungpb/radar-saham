"""Ulasan koin kripto besar: kondisi, risiko, dan riwayat hasil dalam rupiah.

Uji 1 Jan 2027 atas data Coin Metrics (2014 - Mei 2026): tren harga hanya sedikit membantu untuk Bitcoin dan hampir tidak
berguna untuk koin lain, sedangkan lama menyimpan jauh lebih menentukan. Karena itu halaman ini menonjolkan riwayat dan
besarnya kemungkinan rugi, bukan sinyal beli."""
import pandas as pd
import requests

import ambil_data
import emas
import risiko

KOIN = {
    "BTC": {"nama": "Bitcoin", "gecko": "bitcoin", "isi": "Koin pertama dan terbesar. Jumlahnya dibatasi 21 juta.",
            "risiko": "Tidak menghasilkan laba atau bunga, jadi harganya sepenuhnya bergantung pada minat pembeli. Keamanannya terhadap komputer kuantum mulai dipertanyakan."},
    "ETH": {"nama": "Ethereum", "gecko": "ethereum", "isi": "Jaringan untuk menjalankan aplikasi dan token lain. Koinnya dipakai membayar biaya jaringan.",
            "risiko": "Bersaing dengan jaringan lain yang lebih murah dan cepat."},
    "USDT": {"nama": "Tether", "gecko": "tether", "stabil": True, "isi": "Koin yang nilainya dijaga setara 1 dolar AS.",
             "risiko": "Nilainya bergantung pada cadangan perusahaan penerbitnya, dan tidak dijamin LPS."},
    "BNB": {"nama": "BNB", "gecko": "binancecoin", "isi": "Koin milik ekosistem bursa Binance.",
            "risiko": "Nasibnya sangat terikat pada satu perusahaan, yaitu Binance, termasuk masalah hukumnya."},
    "SOL": {"nama": "Solana", "gecko": "solana", "isi": "Jaringan cepat berbiaya rendah untuk aplikasi dan token.",
            "risiko": "Jaringannya pernah beberapa kali berhenti, dan harganya pernah jatuh lebih dari 90%."},
    "XRP": {"nama": "XRP", "gecko": "ripple", "isi": "Koin untuk pengiriman uang antarnegara, terkait perusahaan Ripple.",
            "risiko": "Ripple memegang koin dalam jumlah besar, sehingga penjualan oleh perusahaan bisa menekan harga."},
}


def _tren(s):
    a, b = s.rolling(200).mean(), s.rolling(50).mean()
    return (((s > a) & (b > a)).astype(int) - ((s < a) & (b < a)).astype(int)).where(a.notna())


def faktor(s, btc, makro):
    """+1 mendukung, -1 menekan, 0 netral; hanya memakai data sampai hari itu."""
    f = pd.DataFrame({"tren": _tren(s)})
    if btc is not None:
        f["btc"] = _tren(btc).reindex(s.index).ffill(limit=5)
    d, b = (makro[k].reindex(s.index).ffill(limit=10) for k in ("dolar", "bunga"))
    x = d / d.rolling(200).mean() - 1
    f["dolar"] = (x < -0.01).astype(int) - (x > 0.01).astype(int)
    x = b - b.shift(180)
    f["bunga"] = (x < -0.25).astype(int) - (x > 0.25).astype(int)
    f = f.dropna(subset=["tren"]).fillna(0).astype(int)
    f["skor"] = f.sum(axis=1)
    return f


def _ringkas(x):
    x = x.dropna()
    return None if len(x) < 24 else {"contoh": len(x), "untung": float((x > 0).mean()), "tengah": float(x.median()), "buruk": float(x.quantile(0.1))}


def riwayat(rupiah, skor):
    """Hasil beli sekaligus dan beli dicicil 12 bulan, diukur 1, 2, dan 4 tahun setelah pembelian pertama."""
    p = rupiah.resample("ME").last().dropna()
    if p.index[-1] > rupiah.index[-1]:  # bulan berjalan belum selesai
        p = p.iloc[:-1]
    unit = (1 / p).rolling(12).mean().shift(-11)
    lama = {n: {"sekaligus": _ringkas(p.shift(-b) / p - 1), "cicil": _ringkas(p.shift(-b) * unit - 1)}
            for n, b in (("1 tahun", 12), ("2 tahun", 24), ("4 tahun", 48))}
    naik = (p.shift(-12) / p - 1).dropna()
    klp = skor.resample("ME").last().reindex(naik.index).dropna().map(emas.kelompok)
    return lama, {k: _ringkas(naik.reindex(klp.index)[klp == k]) for k in ("mendukung", "campuran", "menekan")}, str(p.index[0].year)


def _ubah(s, hari):
    lalu = s.loc[:s.index[-1] - pd.Timedelta(days=hari)]
    return float(s.iloc[-1] / lalu.iloc[-1] - 1) if len(lalu) else None


def nilai(kode, s, rupiah, btc, makro, pasar=None):
    k, pasar = KOIN[kode], pasar or {}
    stabil = k.get("stabil", False)
    harian = s.pct_change()
    gejolak = float(harian.iloc[-365:].std() * 365 ** 0.5)
    jatuh = s / s.cummax() - 1
    h = {"kode": kode, "nama": k["nama"], "isi": k["isi"], "catatan": k["risiko"], "stabil": stabil, "usd": float(s.iloc[-1]),
         "rp": float(rupiah.iloc[-1]), "r1h": _ubah(s, 1), "r1b": _ubah(s, 30), "r1t": _ubah(s, 365), "r1t_rp": _ubah(rupiah, 365),
         "puncak": float(s.max()), "dari_puncak": float(jatuh.iloc[-1]), "terdalam": float(jatuh.min()),
         "gejolak": gejolak, "nilai_pasar": pasar.get("market_cap"), "transaksi": pasar.get("total_volume"), "peringkat": pasar.get("market_cap_rank")}
    t, pct = risiko._tingkat, risiko._pct
    if stabil:
        geser = (s.iloc[-365:] - 1).abs()
        h.update(geser=float(geser.iloc[-1]), geser_maks=float(geser.max()), kondisi=None, faktor=[], riwayat=None, menurut=None)
        # Bukan karena harganya bergejolak, tetapi karena bergantung pada penerbit dan tidak dijamin.
        h["risiko"] = {"tingkat": "high" if h["geser_maks"] >= 0.03 else "medium", "faktor": [
            risiko._f("Penyimpangan terbesar dari 1 dolar, setahun", pct(h["geser_maks"], 1), t(h["geser_maks"], 0.01, 0.03)),
            risiko._f("Bergantung pada penerbit", "ya, satu perusahaan", 2), risiko._f("Dijamin LPS", "tidak", 1)]}
        return h
    f = faktor(s, None if kode == "BTC" else btc, makro)
    x = f.iloc[-1]
    lama, menurut, sejak = riwayat(rupiah, f["skor"])
    kond = emas.kelompok(int(x["skor"]))
    kini, lain = menurut[kond], [v for a, v in menurut.items() if v and a != kond]
    beda = kini["untung"] - sum(v["untung"] * v["contoh"] for v in lain) / sum(v["contoh"] for v in lain) if kini and lain else None
    terbukti = bool(kini and kini["contoh"] >= 36 and beda is not None and (beda >= 0.1 if kond == "mendukung" else beda <= -0.1 if kond == "menekan" else False))
    ma = lambda z: float(z.iloc[-1] / z.rolling(200).mean().iloc[-1] - 1)
    jauh = lambda z: f"{ma(z) * 100:+.1f}% dari rata-rata 200 hari".replace(".", ",")
    d, b = makro["dolar"], makro["bunga"]
    b6 = b.loc[:b.index[-1] - pd.Timedelta(days=180)].iloc[-1]
    h.update(kondisi=kond, skor=int(x["skor"]), terbukti=terbukti, riwayat=lama, menurut=menurut, sejak=sejak, faktor=[
        {"nama": f"Tren {k['nama']}", "nilai": jauh(s), "arah": int(x["tren"])},
        *([] if kode == "BTC" else [{"nama": "Tren Bitcoin", "nilai": jauh(btc), "arah": int(x["btc"])}]),
        {"nama": "Dolar AS (DXY)", "nilai": jauh(d), "arah": int(x["dolar"])},
        {"nama": "Bunga obligasi AS 10 tahun", "nilai": f"{b.iloc[-1]:.2f}%, 6 bulan lalu {b6:.2f}%".replace(".", ","), "arah": int(x["bunga"])}])
    # Semua koin selain stablecoin selalu High risk: penurunan 70-90% sudah pernah terjadi pada semuanya.
    h["risiko"] = {"tingkat": "high", "faktor": [
        risiko._f("Penurunan terdalam", pct(-h["terdalam"]), t(-h["terdalam"], 0.35, 0.55)),
        risiko._f("Gejolak harga setahun", pct(gejolak), t(gejolak, 0.30, 0.45)),
        risiko._f("Menghasilkan laba atau bunga", "tidak", 2)]}
    return h


def _opsional(url, **q):
    """Data pelengkap dari layanan gratis. Kalau gagal, kolomnya dikosongkan."""
    try:
        r = requests.get(url, params=q, timeout=20, headers={"User-Agent": "radar-saham"})
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as e:
        print(f"Data pelengkap kripto tidak terbaca: {url.split('/')[2]} ({type(e).__name__})")
        return None


def jalan(cfg):
    pilih = [k for k in cfg.get("kripto", {}).get("koin", list(KOIN)) if k in KOIN]
    mentah = ambil_data.harga([k + "-USD" for k in dict.fromkeys(["BTC", *pilih])] + ["IDR=X", "DX-Y.NYB", "^TNX"], period="max")
    kurang = [s for s in ("BTC-USD", "IDR=X", "DX-Y.NYB", "^TNX") if s not in mentah]
    if kurang:
        raise ValueError(f"data tidak tersedia: {', '.join(kurang)}")
    kurs, makro = emas.bersihkan(mentah["IDR=X"]["Close"]), {"dolar": mentah["DX-Y.NYB"]["Close"], "bunga": mentah["^TNX"]["Close"]}
    btc = mentah["BTC-USD"]["Close"]
    pasar = {x["id"]: x for x in _opsional("https://api.coingecko.com/api/v3/coins/markets", vs_currency="usd", ids=",".join(KOIN[k]["gecko"] for k in pilih)) or []}
    takut = (_opsional("https://api.alternative.me/fng/", limit=1) or {}).get("data") or [None]
    hasil, deret = [], {}
    for k in pilih:
        if k + "-USD" not in mentah:
            print(f"{k}: harga tidak tersedia")
            continue
        s = mentah[k + "-USD"]["Close"]
        rupiah = (s * kurs.reindex(s.index.union(kurs.index)).ffill().reindex(s.index)).dropna()
        hasil.append(nilai(k, s, rupiah, btc, makro, pasar.get(KOIN[k]["gecko"])))
        deret[k] = s
    return {"tanggal": str(btc.index[-1].date()), "kurs": float(kurs.iloc[-1]), "takut": int(takut[0]["value"]) if takut[0] else None, "koin": hasil}, deret
