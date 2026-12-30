"""Reksa dana pasar uang, pendapatan tetap, dan saham.

Sumber: dataset terbuka https://github.com/risan/reksadana-id (harga dari Bibit, bunga deposito dan BI Rate dari
Bank Indonesia). Yang dinilai hanya reksa dana rupiah yang masih aktif dan bisa dibeli di Bibit."""
import json
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

import risiko

REPO = "https://github.com/risan/reksadana-id"
JENIS = {"Pasar Uang": "pasar-uang", "Obligasi": "pendapatan-tetap", "Saham": "saham"}
INDEKS = {"pasar-uang": "bareksa-money-market", "pendapatan-tetap": "bareksa-fixed-income", "saham": "bareksa-equity"}
PAJAK_DEPOSITO = 0.20
# Hasil uji 30 Des 2026 atas dataset yang sama, 2012-2024: reksa dana seperempat teratas dalam 3 tahun,
# seberapa sering tahun berikutnya mengalahkan nilai tengah kelompoknya. 50% = sama dengan tebak koin.
BUKTI = {"pasar-uang": {"menang": 0.85, "contoh": 48, "tahun": 10}, "pendapatan-tetap": {"menang": 0.68, "contoh": 69, "tahun": 12},
         "saham": {"menang": 0.47, "contoh": 96, "tahun": 14}}


def unduh(tujuan):
    def git(*a, di=None):
        subprocess.run(["git", *a], cwd=di, check=True, timeout=300, capture_output=True)
    git("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", REPO, str(tujuan))
    git("sparse-checkout", "set", "--no-cone", "/data/bibit/funds/", "/data/bibit/nav/", "/data/macro/", "/data/benchmarks/", di=tujuan)
    git("checkout", "-q", di=tujuan)
    return Path(tujuan) / "data"


def _deret(p, tgl, nilai):
    d = pd.read_csv(p)
    return pd.Series(d[nilai].values, index=pd.to_datetime(d[tgl])).dropna().sort_index()


def makro(data):
    bi, inf = _deret(data / "macro/bi-rate.csv", "date", "rate"), _deret(data / "macro/inflation.csv", "month", "yoy_percent")
    dep = _deret(data / "macro/deposit-rates.csv", "month", "1m") / 100 * (1 - PAJAK_DEPOSITO)
    return {"bi_rate": float(bi.iloc[-1]), "tanggal_bi_rate": str(bi.index[-1].date()), "inflasi": float(inf.iloc[-1]) / 100,
            "bulan_inflasi": str(inf.index[-1].date())[:7], "deposito": float(dep.iloc[-1]), "deposito_1t": float(dep.iloc[-12:].mean()),
            "deposito_3t": float(dep.iloc[-36:].mean()), "bulan_deposito": str(dep.index[-1].date())[:7]}


def nab(p):
    d = pd.read_csv(p)
    s = pd.Series(d["nav_adjusted"].fillna(d["nav"]).values, index=pd.to_datetime(d["date"])).dropna().sort_index()
    return s[(s > 0) & ~s.index.duplicated(keep="last")]


def hasil(s, bulan, per_tahun=False):
    awal = s.index[-1] - pd.DateOffset(months=bulan)
    if s.index[0] > awal:
        return None
    r = float(s.iloc[-1] / s.loc[:awal].iloc[-1])
    return r ** (12 / bulan) - 1 if per_tahun else r - 1


def ukur(s):
    y1, y3 = (s.loc[s.index[-1] - pd.DateOffset(years=n):] for n in (1, 3))
    return {"r1b": hasil(s, 1), "r6b": hasil(s, 6), "r1t": hasil(s, 12), "r3t": hasil(s, 36, True), "r5t": hasil(s, 60, True),
            "gejolak": float(y1.pct_change().std() * 252 ** 0.5) if len(y1) > 100 else None,
            "jatuh": abs(float((y3 / y3.cummax() - 1).min())) if hasil(s, 36) is not None else None,
            "umur": (s.index[-1] - s.index[0]).days / 365.25}


def _pct(x, d=1):
    return "tidak ada data" if x is None else f"{x * 100:.{d}f}%".replace(".", ",")


def _rp(x):
    return "tidak ada data" if not x else f"Rp{x / 1e12:.1f} T".replace(".", ",") if x >= 1e12 else f"Rp{x / 1e9:.0f} M"


def _s(nama, nilai, lolos):
    return {"nama": nama, "nilai": nilai, "lolos": None if lolos is None else bool(lolos)}


def _banding(a, b, balik=False):
    return None if a is None or b is None else a <= b if balik else a >= b


def syarat(j, f, tengah, mk):
    besar = lambda batas: _s(f"Dana kelolaan minimal {_rp(batas)}", _rp(f["dana"]), None if not f["dana"] else f["dana"] >= batas)
    umur = lambda n: _s(f"Umur minimal {n} tahun", f"{f['umur']:.0f} tahun", f["umur"] >= n)
    if j == "pasar-uang":
        return [_s("Hasil 1 tahun di atas deposito", f"{_pct(f['r1t'])} vs {_pct(mk['deposito_1t'])}", _banding(f["r1t"], mk["deposito_1t"])),
                _s("Hasil 3 tahun di atas rata-rata kelompok", f"{_pct(f['r3t'])} vs {_pct(tengah['r3t'])}", _banding(f["r3t"], tengah["r3t"])),
                _s("Hampir tidak pernah turun (maks 0,5%)", _pct(f["jatuh"], 2), _banding(f["jatuh"], 0.005, True)), besar(200e9), umur(3)]
    if j == "pendapatan-tetap":
        return [_s("Hasil 3 tahun di atas rata-rata kelompok", f"{_pct(f['r3t'])} vs {_pct(tengah['r3t'])}", _banding(f["r3t"], tengah["r3t"])),
                _s("Hasil 3 tahun di atas deposito", f"{_pct(f['r3t'])} vs {_pct(mk['deposito_3t'])}", _banding(f["r3t"], mk["deposito_3t"])),
                _s("Penurunan terdalam 3 tahun maks 10%", _pct(f["jatuh"]), _banding(f["jatuh"], 0.10, True)), besar(200e9), umur(3)]
    return [_s("Biaya tahunan maks 2,5%", _pct(f["biaya"]), _banding(f["biaya"], 0.025, True)),
            _s("Penurunan 3 tahun tidak lebih dalam dari kelompok", f"{_pct(f['jatuh'], 0)} vs {_pct(tengah['jatuh'], 0)}", _banding(f["jatuh"], tengah["jatuh"], True)),
            besar(100e9), umur(5)]


def tingkat_risiko(j, f):
    t, d = risiko._tingkat, f["dana"] or 0
    faktor = [risiko._f("Jenis aset", {"pasar-uang": "deposito dan surat utang pendek", "pendapatan-tetap": "obligasi", "saham": "saham"}[j],
                        {"pasar-uang": 0, "pendapatan-tetap": 1, "saham": 2}[j]),
              f["gejolak"] is not None and risiko._f("Gejolak harga setahun", _pct(f["gejolak"]), t(f["gejolak"], 0.01, 0.10)),
              f["jatuh"] is not None and risiko._f("Penurunan terdalam 3 tahun", _pct(f["jatuh"]), t(f["jatuh"], 0.02, 0.20)),
              risiko._f("Dana kelolaan", _rp(d), 0 if d >= 500e9 else 1 if d >= 100e9 else 2),
              risiko._f("Umur", f"{f['umur']:.0f} tahun", 0 if f["umur"] >= 5 else 1 if f["umur"] >= 3 else 2)]
    faktor = [x for x in faktor if x]
    rasio = sum(x["poin"] for x in faktor) / (2 * len(faktor))
    n = 0 if rasio < 0.29 else 1 if rasio < 0.59 else 2
    # Harga obligasi dan saham bisa turun kapan saja, jadi hanya pasar uang yang boleh berlabel Low risk.
    return {"tingkat": ("low", "medium", "high")[max(n, 0 if j == "pasar-uang" else 1)], "faktor": faktor}


def _peringkat(d, kunci, kecil_bagus=False):
    ada = sorted((f[kunci] for f in d if f[kunci] is not None), reverse=not kecil_bagus)
    return {f["id"]: 1 - ada.index(f[kunci]) / max(1, len(ada) - 1) if f[kunci] is not None else 0 for f in d}


def nilai(data, ihsg=None):
    mk, daftar, nilai_nab = makro(data), [], {}
    for p in sorted((data / "bibit/funds").glob("*.json")):
        try:
            f = json.loads(p.read_text("utf-8"))
        except ValueError:
            continue
        if not isinstance(f, dict) or f.get("type") not in JENIS or not f.get("tradeable") or f.get("notbuyable") or \
                (f.get("currency_exchange") or {}).get("currency") != "IDR":
            continue
        q = data / "bibit/nav" / f"{f['symbol']}.csv"
        if not q.exists():
            continue
        s = nab(q)
        if len(s) < 30:
            continue
        biaya = (f.get("expenseratio") or {}).get("percentage")
        dana = (f.get("aum") or {}).get("value")
        daftar.append({"id": f["symbol"], "nama": f["name"], "jenis": JENIS[f["type"]], "tgl": str(s.index[-1].date()), "nab": float(s.iloc[-1]),
                       "manajer": (f.get("investment_manager") or {}).get("name", "").removesuffix(", PT").removeprefix("PT ").replace(" (Persero)", "").strip(),
                       "syariah": bool(f.get("sharia")), "indeks": bool(f.get("index")), "etf": bool(f.get("etf")), "dividen": bool(f.get("is_has_dividend")),
                       "minimal": f.get("minbuy") or None, "biaya": biaya or None, "dana": dana or None,
                       "aset": [{"nama": a["name"], "persen": a["percentage"]} for a in (f.get("asset") or [])[:5]],
                       "isi": [h["name"] for h in (f.get("holding") or [])[:10]], **ukur(s)})
        nilai_nab[f["symbol"]] = s
    if not daftar:
        raise ValueError("tidak ada reksa dana yang terbaca")
    terbaru = max(f["tgl"] for f in daftar)
    batas = str((pd.Timestamp(terbaru) - pd.Timedelta(days=10)).date())
    daftar = [f for f in daftar if f["tgl"] >= batas]
    hasil_jenis = {}
    for j in INDEKS:
        d = [f for f in daftar if f["jenis"] == j]
        if not d:
            continue
        med = lambda k: float(pd.Series([f[k] for f in d if f[k] is not None], dtype=float).median()) if any(f[k] is not None for f in d) else None
        tengah = {k: med(k) for k in ("r1t", "r3t", "r5t", "jatuh", "biaya")}
        r3, jt, by = _peringkat(d, "r3t"), _peringkat(d, "jatuh", True), _peringkat(d, "biaya", True)
        dn = _peringkat(d, "dana")
        for f in d:
            f["syarat"] = syarat(j, f, tengah, mk)
            gagal, kurang = sum(x["lolos"] is False for x in f["syarat"]), any(x["lolos"] is None for x in f["syarat"])
            f["status"] = "data kurang" if kurang and not gagal else "lolos" if not gagal else "pantau" if gagal == 1 and not kurang else "gugur"
            i = f["id"]
            # Kinerja lampau hanya dipakai di jenis yang terbukti berlanjut; reksa dana saham dinilai dari biaya dan ketahanan.
            f["skor"] = round(100 * (0.4 * by[i] + 0.4 * jt[i] + 0.2 * dn[i] if j == "saham" else 0.6 * r3[i] + 0.25 * jt[i] + 0.15 * dn[i]))
            f["risiko"] = tingkat_risiko(j, f)
        hasil_jenis[j] = {"tengah": tengah, "bukti": BUKTI[j], "jumlah": len(d)}
    banding = {}
    for j, n in INDEKS.items():
        p = data / "benchmarks" / f"{n}.csv"
        if p.exists():
            banding[j] = _deret(p, "date", "value")
    pasar = {"r1t": hasil(ihsg, 12), "r3t": hasil(ihsg, 36, True), "r5t": hasil(ihsg, 59, True)} if ihsg is not None and len(ihsg) else None
    return {"tanggal": terbaru, "makro": mk, "ihsg": pasar, "jenis": hasil_jenis, "daftar": daftar}, \
        {f["id"]: nilai_nab[f["id"]] for f in daftar}, banding


def jalan(ihsg=None):
    with tempfile.TemporaryDirectory() as t:
        return nilai(unduh(Path(t) / "rd"), ihsg)
