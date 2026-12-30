"""Penilaian emas: tren, kondisi global, kondisi nasional, dan bukti dari riwayat harga.
Rumus di sini hanya memakai data sampai tanggal yang dinilai, jadi bisa diuji ke masa lalu."""
import pandas as pd

import ambil_data

ONS = 31.1034768
SIMBOL = {"emas": "GC=F", "kurs": "IDR=X", "dolar": "DX-Y.NYB", "bunga": "^TNX", "vix": "^VIX", "ihsg": "^JKSE"}
BAWAAN = {
    # Emas Antam 1 gram, 30 Des 2026: beli Rp2.426.070 (termasuk PPh 0,25%), buyback Rp2.120.000
    "produk": "Antam 1 gram", "harga_beli": 2426070, "harga_jual_kembali": 2120000, "tanggal_harga": "2026-12-30",
    "bi_rate": 6.25, "tanggal_bi_rate": "2026-12-16",
}


def bersihkan(s):
    """Yahoo kadang memuat kurs yang salah satu digit. Buang yang melenceng >8% dari sekitarnya."""
    tengah = s.rolling(11, center=True, min_periods=3).median()
    return s[(s / tengah - 1).abs() <= 0.08]


def gabung(mentah):
    kurang = [k for k in ("emas", "kurs", "dolar", "bunga") if SIMBOL[k] not in mentah]
    if kurang:
        raise ValueError(f"data tidak tersedia: {', '.join(kurang)}")
    kol = {k: mentah[s]["Close"] for k, s in SIMBOL.items() if s in mentah}
    kol["kurs"] = bersihkan(kol["kurs"])
    d = pd.concat(kol, axis=1).sort_index().ffill(limit=10)
    for k in ("vix", "ihsg"):
        if k not in d:
            d[k] = float("nan")
    d = d.dropna(subset=["emas", "kurs"])
    d["gram"] = d["emas"] / ONS * d["kurs"]
    return d


def faktor(d):
    """Nilai tiap faktor per hari: +1 mendukung harga emas rupiah, -1 menekan, 0 netral."""
    ma = lambda k, n: d[k].rolling(n).mean()
    f = pd.DataFrame(index=d.index)
    atas, silang = d["emas"] > ma("emas", 200), ma("emas", 50) > ma("emas", 200)
    f["tren"] = (atas & silang).astype(int) - (~atas & ~silang).astype(int)
    f["dolar"] = -((d["dolar"] / ma("dolar", 200) - 1).apply(lambda x: (x > 0.01) - (x < -0.01) if x == x else 0))
    f["bunga"] = -((d["bunga"] - d["bunga"].shift(126)).apply(lambda x: (x > 0.25) - (x < -0.25) if x == x else 0))
    f["vix"] = (d["vix"] > 25).astype(int)
    f["rupiah"] = (d["kurs"] / ma("kurs", 200) - 1).apply(lambda x: (x > 0.01) - (x < -0.01) if x == x else 0)
    f = f[ma("emas", 200).notna() & d["bunga"].shift(126).notna() & ma("dolar", 200).notna()]
    f["skor"] = f.sum(axis=1)
    return f


def kelompok(skor):
    return "mendukung" if skor >= 2 else "menekan" if skor <= -2 else "campuran"


def riwayat(d, f, impas):
    """Apa yang terjadi 1 dan 3 tahun setelah tiap akhir bulan, dipisah menurut kondisinya."""
    bln = pd.DataFrame({"gram": d["gram"], "skor": f["skor"]}).dropna().resample("ME").last().dropna()
    hasil = {}
    for nama, n in (("1 tahun", 12), ("3 tahun", 36)):
        naik = (bln["gram"].shift(-n) / bln["gram"] - 1).dropna()
        klp = bln["skor"].reindex(naik.index).map(kelompok)
        hasil[nama] = {}
        for k in ("semua", "mendukung", "campuran", "menekan"):
            x = naik if k == "semua" else naik[klp == k]
            hasil[nama][k] = None if len(x) < 12 else {
                "bulan": len(x), "tengah": float(x.median()), "bawah": float(x.quantile(0.1)), "atas": float(x.quantile(0.9)),
                "naik": float((x > 0).mean()), "balik_modal": float((x > impas).mean())}
    return hasil, (str(bln.index[0].year) if len(bln) else None)


def nilai(d, cfg):
    f = faktor(d)
    if f.empty:
        raise ValueError("riwayat harga emas terlalu pendek")
    a, x = d.iloc[-1], f.iloc[-1]
    impas = cfg["harga_beli"] / cfg["harga_jual_kembali"] - 1
    k = kelompok(int(x["skor"]))
    hist, sejak = riwayat(d, f, impas)
    kini, semua = hist["1 tahun"][k], hist["1 tahun"]["semua"]
    # Sinyal hanya boleh dipercaya kalau di masa lalu memang membedakan hasil.
    beda = kini["balik_modal"] - semua["balik_modal"] if kini and semua else None
    # Bulan yang berurutan saling tumpang tindih, jadi contoh di bawah 36 bulan belum cukup.
    terbukti = beda is not None and kini["bulan"] >= 36 and (beda >= 0.05 if k == "mendukung" else beda <= -0.05 if k == "menekan" else True)
    lalu = lambda kol, n: float(a[kol] / d[kol].iloc[-1 - n] - 1) if len(d) > n else None
    ang = lambda v, n=2: "tidak ada data" if v != v else f"{v:,.{n}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    persen = lambda v: "tidak ada data" if v is None or v != v else f"{v * 100:+.1f}%".replace(".", ",")
    ma200 = lambda kol: float(a[kol] / d[kol].rolling(200).mean().iloc[-1] - 1)
    daftar = [
        {"kelompok": "Harga emas", "nama": "Tren emas dunia", "nilai": f"{persen(ma200('emas'))} dari rata-rata 200 hari", "arah": int(x["tren"])},
        {"kelompok": "Global", "nama": "Dolar AS (DXY)", "nilai": f"{ang(a['dolar'], 1)}, {persen(ma200('dolar'))} dari rata-rata 200 hari", "arah": int(x["dolar"])},
        {"kelompok": "Global", "nama": "Bunga obligasi AS 10 tahun", "nilai": f"{ang(a['bunga'])}%, 6 bulan lalu {ang(d['bunga'].iloc[-127])}%", "arah": int(x["bunga"])},
        {"kelompok": "Global", "nama": "Ketakutan pasar (VIX)", "nilai": ang(a["vix"], 1), "arah": int(x["vix"])},
        {"kelompok": "Nasional", "nama": "Kurs rupiah", "nilai": f"Rp{ang(a['kurs'], 0)}, {persen(ma200('kurs'))} dari rata-rata 200 hari", "arah": int(x["rupiah"])},
        {"kelompok": "Nasional", "nama": "IHSG", "nilai": f"{persen(ma200('ihsg'))} dari rata-rata 200 hari", "arah": None},
        {"kelompok": "Nasional", "nama": "BI Rate", "nilai": f"{ang(cfg['bi_rate'])}% (per {cfg['tanggal_bi_rate']})", "arah": None},
    ]
    puncak = float(d["emas"].max())
    return {
        "tanggal": str(d.index[-1].date()), "usd": float(a["emas"]), "kurs": float(a["kurs"]), "gram": float(a["gram"]),
        "ubah_1b": lalu("gram", 21), "ubah_1t": lalu("gram", 252), "dari_puncak": float(a["emas"] / puncak - 1), "puncak": puncak,
        "skor": int(x["skor"]), "kondisi": k, "terbukti": bool(terbukti), "faktor": daftar, "riwayat": hist, "sejak": sejak,
        "produk": {**{q: cfg[q] for q in ("produk", "harga_beli", "harga_jual_kembali", "tanggal_harga")}, "impas": impas,
                   "premi": cfg["harga_beli"] / float(a["gram"]) - 1},
        "usia_data_manual": (d.index[-1] - pd.Timestamp(cfg["tanggal_harga"])).days,
    }


def jalan(cfg, makro=None):
    d = gabung(ambil_data.harga(list(SIMBOL.values()), period="max"))
    atur = {**BAWAAN, **cfg.get("emas", {})}
    if makro and makro["tanggal_bi_rate"] >= atur["tanggal_bi_rate"]:  # BI Rate otomatis dari Bank Indonesia
        atur.update(bi_rate=makro["bi_rate"], tanggal_bi_rate=makro["tanggal_bi_rate"])
    deret = {"gram": d["gram"], "usd": d["emas"], "gram200": d["gram"].rolling(200).mean(), "usd200": d["emas"].rolling(200).mean()}
    return nilai(d, atur), deret
