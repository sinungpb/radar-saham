"""Semua rumus. Tidak ada akses internet di sini, jadi mudah diuji."""
import math
from statistics import median

import pandas as pd

SIKLIKAL = {"Energy", "Basic Materials"}


# ---------- alat bantu ----------
def fraksi(h):
    return 1 if h < 200 else 2 if h < 500 else 5 if h < 2000 else 10 if h < 5000 else 25


def bulat(h, naik=False):
    f = fraksi(h)
    return int((math.ceil if naik else math.floor)(h / f + (-1e-9 if naik else 1e-9)) * f)


def indikator(df):
    d = df.copy()
    c = d["Close"]
    for n in (20, 50, 200):
        d[f"ma{n}"] = c.rolling(n).mean()
    lalu = c.shift()
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - lalu).abs(), (d["Low"] - lalu).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    beda = c.diff()
    naik = beda.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    turun = (-beda.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    d["rsi"] = 100 * naik / (naik + turun).where(lambda x: x > 0)
    d["vol_rasio"] = d["Volume"] / d["Volume"].shift().rolling(20).mean().where(lambda x: x > 0)
    d["nilai20"] = (c * d["Volume"]).rolling(20).mean()
    d["puncak20"] = d["High"].shift().rolling(20).max()
    rentang = (d["High"] - d["Low"]).where(lambda x: x > 0)
    d["posisi"] = ((c - d["Low"]) / rentang).fillna(0.5)
    return d


# ---------- fundamental ----------
def _kurs(fx, tgl):
    s = fx.loc[:pd.Timestamp(tgl)]
    return float(s.iloc[-1] if len(s) else fx.iloc[0])


def _laba_ttm(f):
    q = f["kuartal"][-4:]
    if len(q) == 4:
        hari = (pd.Timestamp(q[-1]["tgl"]) - pd.Timestamp(q[0]["tgl"])).days
        if 260 <= hari <= 290 and q[-1]["tgl"] >= f["tahunan"][-1]["tgl"]:
            return sum(x["laba"] for x in q)
    return f["tahunan"][-1]["laba"]


def _nama_kuartal(tgl):
    t = pd.Timestamp(tgl)
    return f"Q{(t.month + 2) // 3} {t.year}"


def _yoy_kuartal(f):
    """Kuartal terbaru yang punya pembanding tahun lalu. Yahoo sering melewatkan satu kuartal, jadi boleh
    mundur satu kuartal, asalkan laba 12 bulan terakhir juga dibandingkan dengan tahun buku terakhir."""
    q = f["kuartal"]
    for mundur, kini in enumerate(reversed(q[-2:])):
        for lalu in q:
            if 350 <= (pd.Timestamp(kini["tgl"]) - pd.Timestamp(lalu["tgl"])).days <= 380 and lalu["laba"]:
                g = (kini["laba"] - lalu["laba"]) / abs(lalu["laba"])
                h = {"yoy": g, "kuartal": _nama_kuartal(kini["tgl"]), "naik": g > 0 and kini["laba"] > 0,
                     "teks": f"{_nama_kuartal(kini['tgl'])} {_pct(g)}"}
                if mundur:
                    tahun, ttm = f["tahunan"][-1]["laba"], _laba_ttm(f)
                    if ttm == tahun or not tahun:
                        return None
                    t = (ttm - tahun) / abs(tahun)
                    h["naik"] = h["naik"] and t > 0
                    h["teks"] += f", 12 bulan {_pct(t)}"
                return h
    return None


def nilai_wajar(f, df, fx, cfg):
    """Median dari tiga taksiran per saham (rupiah), beserta rinciannya."""
    th, akhir, n = f["tahunan"], f["neraca_akhir"], f["jumlah_saham"]
    if not th or not akhir or not n or f["mata_uang"] not in ("IDR", "USD"):
        return None
    usd = f["mata_uang"] == "USD"
    k = (lambda t: _kurs(fx, t)) if usd else (lambda t: 1.0)
    kini = float(fx.iloc[-1]) if usd else 1.0
    harga_kini = float(df["Close"].iloc[-1])

    ttm = _laba_ttm(f)
    laba_normal = ttm
    if f["sektor"] in SIKLIKAL:
        laba_normal = min(ttm, sum(t["laba"] for t in th) / len(th))
    eps, bvps = laba_normal * kini / n, akhir["ekuitas"] * kini / n
    per_h, pbv_h, roe_h = [], [], []
    for t in th:
        tgl = pd.Timestamp(t["tgl"])
        if t["ekuitas"] and t["ekuitas"] > 0:
            roe_h.append(t["laba"] / t["ekuitas"])
        lampau = df.loc[:tgl]
        if not len(lampau) or (tgl - lampau.index[-1]).days > 10 or not t["saham"]:
            continue
        split = df.loc[df.index > tgl, "Split"]
        faktor = float(split[split > 0].prod()) if (split > 0).any() else 1.0
        kap = float(lampau["Close"].iloc[-1]) * t["saham"] * faktor / k(tgl)
        if t["laba"] > 0:
            per_h.append(kap / t["laba"])
        if t["ekuitas"] and t["ekuitas"] > 0:
            pbv_h.append(kap / t["ekuitas"])
    roe = ttm / akhir["ekuitas"] if akhir["ekuitas"] and akhir["ekuitas"] > 0 else None
    per_med = median(per_h) if len(per_h) >= 2 else None
    pbv_med = median(pbv_h) if len(pbv_h) >= 2 else None
    est = {}
    if per_med and eps > 0:
        est["PER historis"] = min(per_med, 25) * eps
    if pbv_med and bvps > 0:
        est["PBV historis"] = pbv_med * bvps
    if roe_h and bvps > 0:
        r, g = cfg["biaya_modal"], cfg["pertumbuhan_jangka_panjang"]
        x = (min(sum(roe_h) / len(roe_h), 0.25) - g) / (r - g)
        if x > 0:
            est["ROE terhadap biaya modal"] = x * bvps
    eps_ttm = ttm * kini / n
    return {
        "nilai": median(est.values()) if len(est) >= 2 else None, "rinci": est,
        "per": harga_kini / eps_ttm if eps_ttm > 0 else None,
        "pbv": harga_kini / bvps if bvps > 0 else None,
        "ttm": ttm, "per_median": per_med, "pbv_median": pbv_med, "roe": roe,
    }


def _syarat(nama, nilai, lolos):
    """lolos: True, False, atau None bila datanya tidak ada."""
    return {"nama": nama, "nilai": nilai, "lolos": None if lolos is None else bool(lolos)}


def _pct(x, d=0):
    return "tidak ada data" if x is None else f"{x * 100:.{d}f}%".replace(".", ",")


def _x(x):
    return "tidak ada data" if x is None else f"{x:.1f}x".replace(".", ",")


def panjang(f, w, harga_kini, cfg):
    th, akhir = f["tahunan"], f["neraca_akhir"]
    bank = f["sektor"] == "Financial Services"
    roe, batas = w["roe"], cfg["roe_min_bank"] if bank else cfg["roe_min"]
    s = [_syarat(f"ROE di atas {_pct(batas)}", _pct(roe), None if roe is None else roe >= batas)]
    ek = akhir["ekuitas"]
    if bank:
        ea = ek / akhir["aset"] if akhir["aset"] else None
        s.append(_syarat(f"Ekuitas/aset di atas {_pct(cfg['ekuitas_aset_min_bank'])}", _pct(ea, 1),
                         None if ea is None else ea >= cfg["ekuitas_aset_min_bank"]))
    else:
        der = akhir["utang"] / ek if akhir["utang"] is not None and ek > 0 else None
        s.append(_syarat("Utang/ekuitas di bawah " + _x(cfg["der_maks"]), _x(der) if ek > 0 else "ekuitas negatif",
                         False if ek <= 0 else None if der is None else der <= cfg["der_maks"]))
        ko = [t["kas_operasi"] for t in th if t["kas_operasi"] is not None][-3:]
        s.append(_syarat("Kas operasi positif 3 tahun", f"{sum(x > 0 for x in ko)} dari {len(ko)} tahun",
                         None if len(ko) < 3 else all(x > 0 for x in ko)))
        kini = f.get("kas_12_bulan")
        if kini and kini[1] > th[-1]["tgl"]:  # tahunan bisa sehat padahal tahun berjalan sudah minus
            s.append(_syarat("Kas operasi 12 bulan terakhir positif", "positif" if kini[0] > 0 else "negatif", kini[0] > 0))
    lb = [t["laba"] for t in th]
    cagr = (lb[-1] / lb[0]) ** (1 / (len(lb) - 1)) - 1 if len(lb) >= 3 and lb[0] > 0 and lb[-1] > 0 else None
    s.append(_syarat("Laba tumbuh, tanpa tahun rugi",
                     f"{_pct(cagr)} per tahun" if cagr is not None else
                     ("ada tahun rugi" if len(lb) >= 3 else "tidak ada data"),
                     None if len(lb) < 3 else min(lb) > 0 and lb[-1] > lb[0]))
    sehat = all(x["lolos"] for x in s)
    diskon = 1 - harga_kini / w["nilai"] if w["nilai"] else None
    s.append(_syarat(f"Diskon minimal {_pct(cfg['diskon_min'])}", _pct(diskon),
                     None if diskon is None else diskon >= cfg["diskon_min"]))
    mutu = [x["lolos"] is True for x in s[:-1]]
    skor = 60 * sum(mutu) / len(mutu)
    skor += 40 * max(0, min(1, (diskon or 0) / 0.4))
    kurang = any(x["lolos"] is None for x in s)
    gagal = any(x["lolos"] is False for x in s[:-1])
    status = "lolos" if all(x["lolos"] for x in s) else "gugur" if gagal else \
        "data kurang" if kurang else "pantau"
    return {"status": status, "skor": round(skor), "syarat": s, "sehat": sehat, "bank": bank,
            "nilai_wajar": bulat(w["nilai"]) if w["nilai"] else None, "diskon": diskon,
            "harga_masuk_maks": bulat(w["nilai"] * (1 - cfg["diskon_min"])) if w["nilai"] else None,
            "rinci_nilai": {k: bulat(v) for k, v in w["rinci"].items()},
            "kas_belum_dicek": not bank and not (f.get("kas_12_bulan") and f["kas_12_bulan"][1] > th[-1]["tgl"]),
            "taksiran_berjauhan": bool(w["nilai"]) and min(w["rinci"].values()) < harga_kini < w["nilai"],
            "siklikal": f["sektor"] in SIKLIKAL}


def menengah(f, w, d, cfg, nilai_min):
    a = d.iloc[-1]
    c, atr = float(a["Close"]), float(a["atr"])
    y = _yoy_kuartal(f)
    murah = None
    if w["per"] and w["per_median"]:
        murah = w["per"] < w["per_median"]
        teks = f"{_x(w['per'])} vs median {_x(w['per_median'])}"
    elif w["pbv"] and w["pbv_median"]:
        murah = w["pbv"] < w["pbv_median"]
        teks = f"PBV {_x(w['pbv'])} vs median {_x(w['pbv_median'])}"
    else:
        teks = "tidak ada data"
    ma50_lalu = d["ma50"].iloc[-21] if len(d) > 21 else float("nan")
    ada = not pd.isna(ma50_lalu)
    s = [
        _syarat("Laba kuartal naik dari tahun lalu", y["teks"] if y else "tidak ada data",
                None if y is None else y["naik"]),
        _syarat("PER di bawah median historis", teks, murah),
        _syarat("Tren naik (di atas MA50, MA50 menanjak)", f"MA50 {bulat(a['ma50']):,}".replace(",", ".") if ada else "tidak ada data",
                None if not ada else c > a["ma50"] and a["ma50"] > ma50_lalu),
        _syarat("Belum terlalu panas", f"RSI {a['rsi']:.0f}",
                a["rsi"] <= cfg["rsi_maks"] and c <= a["ma20"] * (1 + cfg["jarak_ma20_maks"])),
        _syarat("Likuid", f"Rp{a['nilai20'] / 1e9:.0f} M per hari", a["nilai20"] >= nilai_min),
    ]
    hi = bulat(c)
    lo = bulat(max(c - atr, min(float(a["ma20"]), c)))
    sl = bulat(lo - 1.5 * atr)
    tp = bulat(hi + 2 * (hi - sl))
    gagal, kurang = any(x["lolos"] is False for x in s), any(x["lolos"] is None for x in s)
    return {"status": "gugur" if gagal else "data kurang" if kurang else "lolos",
            "skor": round(100 * sum(x["lolos"] is True for x in s) / len(s)), "syarat": s,
            "yoy": y["yoy"] if y else None, "kuartal": y["kuartal"] if y else None,
            "masuk": [lo, hi], "cut_loss": sl, "target": tp}


# ---------- harian ----------
def sinyal_harian(d, cfg):
    """Semua hari yang memenuhi syarat + rencana untuk hari bursa berikutnya.
    Fungsi yang sama dipakai untuk rencana besok dan uji historis."""
    c, atr = d["Close"], d["atr"]
    umum = ((d["nilai20"] >= cfg["nilai_transaksi_min"]) & (d["vol_rasio"] >= cfg["lonjakan_volume_min"])
            & (atr / c >= cfg["atr_persen_min"]) & (c > d["ma20"]) & (d["ma20"] > d["ma50"])
            & (c > c.shift()) & (d["posisi"] >= 0.6) & (d["rsi"] <= 75))
    tembus = umum & (c > d["puncak20"])
    pantul = umum & ~tembus & (d["Low"] <= d["ma20"] * 1.01) & (c > d["Open"])
    hasil = []
    for tgl in d.index[tembus | pantul]:
        x = d.loc[tgl]
        h, a = float(x["Close"]), float(x["atr"])
        hi, lo = bulat(h + 0.1 * a), bulat(h - 0.25 * a)
        sl, tp = bulat(hi - cfg["sl_atr"] * a), bulat(hi + cfg["tp_atr"] * a)
        if not sl < lo or tp <= hi or (tp - hi) / (hi - sl) < 1.3:
            continue
        hasil.append({"tgl": tgl, "pola": "Breakout" if tembus[tgl] else "Pantulan MA20",
                      "tutup": int(round(h)), "masuk": [lo, hi], "target": tp, "cut_loss": sl,
                      "vol_rasio": float(x["vol_rasio"]), "rsi": float(x["rsi"]),
                      "skor": min(float(x["vol_rasio"]), 5) / 5 * 60 + float(x["posisi"]) * 40})
    return hasil


def simulasi(r, bar, beli=0.0015, jual=0.0025):
    """Hasil satu rencana pada bar hari berikutnya. Anggapan selalu yang lebih buruk:
    bila target dan cut loss sama-sama tersentuh, dihitung cut loss."""
    o, hi_, lo_, c = (float(bar[k]) for k in ("Open", "High", "Low", "Close"))
    batas = r["masuk"][1]
    if o <= r["cut_loss"]:
        return {"hasil": "batal", "sebab": "dibuka di bawah cut loss"}
    if o <= batas:
        isi, sejak_buka = o, True
    elif lo_ <= batas:
        isi, sejak_buka = batas, False
    else:
        return {"hasil": "batal", "sebab": "harga tidak turun ke area masuk"}
    if lo_ <= r["cut_loss"]:
        keluar, hasil = r["cut_loss"], "cut loss"
    elif (sejak_buka and hi_ >= r["target"]) or c >= r["target"]:
        keluar, hasil = r["target"], "target"
    else:
        keluar, hasil = c, "tutup hari"
    return {"hasil": hasil, "isi": isi, "keluar": keluar,
            "bersih": keluar * (1 - jual) / (isi * (1 + beli)) - 1}


def ringkas(hasil):
    jadi = [h for h in hasil if h["hasil"] != "batal"]
    if not jadi:
        return {"transaksi": 0, "batal": len(hasil)}
    b = [h["bersih"] for h in jadi]
    return {"transaksi": len(b), "batal": len(hasil) - len(b),
            "persen_untung": sum(x > 0 for x in b) / len(b), "rata_bersih": sum(b) / len(b),
            "terburuk": min(b), "kena_target": sum(h["hasil"] == "target" for h in jadi) / len(b),
            "kena_cut_loss": sum(h["hasil"] == "cut loss" for h in jadi) / len(b)}


def uji_historis(data, cfg, beli, jual, hari=500):
    """data: {kode: df indikator}. Tiap hari hanya diambil saham berskor tertinggi, sama seperti rekomendasi."""
    per_hari = {}
    for kode, d in data.items():
        for r in sinyal_harian(d, cfg):
            per_hari.setdefault(r["tgl"], []).append((r["skor"], kode, r))
    semua = sorted({t for d in data.values() for t in d.index})[-hari:]
    if not semua:
        return {"transaksi": 0, "batal": 0}
    keluar = []
    for tgl, calon in per_hari.items():
        if tgl < semua[0]:
            continue
        for _, kode, r in sorted(calon, key=lambda z: (-z[0], z[1]))[:cfg["maks_saham"]]:
            d = data[kode]
            i = d.index.get_loc(tgl) + 1
            if i < len(d):
                keluar.append(simulasi(r, d.iloc[i], beli, jual))
    return {**ringkas(keluar), "dari": str(semua[0].date()), "sampai": str(semua[-1].date())}


# ---------- peringatan ----------
def tanpa_efek_dividen(d, n=60):
    """Harga penutupan n hari terakhir, dengan harga sebelum ex-date dikurangi dividennya.
    Pada ex-date harga wajar turun sebesar dividen, dan itu bukan tanda pelemahan."""
    d = d.iloc[-n:]
    if "Dividen" not in d:
        return d["Close"]
    sesudahnya = d["Dividen"].iloc[::-1].cumsum().iloc[::-1] - d["Dividen"]
    return d["Close"] - sesudahnya


def peringatan(d):
    c = tanpa_efek_dividen(d)
    ma20 = c.rolling(20).mean()
    kini, lalu = float(c.iloc[-1]), float(c.iloc[-2])
    p = []
    ubah = kini / lalu - 1
    if ubah <= -0.05:
        p.append(f"turun {_pct(-ubah, 1)} dalam sehari")
    if kini < ma20.iloc[-1] and lalu >= ma20.iloc[-2]:
        p.append("tembus ke bawah MA20" + (" dengan volume besar" if d["vol_rasio"].iloc[-1] >= 1.5 else ""))
    jatuh = 1 - kini / c.iloc[-20:].max()
    if jatuh >= 0.08 and kini < ma20.iloc[-1]:
        p.append(f"sudah {_pct(jatuh)} di bawah puncak 20 hari")
    return p


def pasar(d):
    a = d.iloc[-1]
    atas50, atas200 = a["Close"] > a["ma50"], a["Close"] > a["ma200"]
    return {"ihsg": float(a["Close"]), "ubah": float(a["Close"] / d["Close"].iloc[-2] - 1),
            "kondisi": "mendukung" if atas50 and atas200 else "lemah" if not atas50 and not atas200 else "campuran"}
