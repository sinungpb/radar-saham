import json
import math
import os
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ambil_data
import analisa
import emas
import grafik
import kirim_telegram
import kripto
import kunci
import reksadana
import risiko

AKAR = Path(__file__).resolve().parent.parent
WEB = AKAR / "web"
DATA = AKAR / "kerja"  # folder sementara; hasilnya dipindahkan ke web oleh kunci.terbitkan
GRAFIK = DATA / "grafik"
ARSIP = AKAR / "data" / "fundamental.json"  # tidak ikut diterbitkan ke web
WIB = timezone(timedelta(hours=7))
BULAN = "Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des".split()


def baca(p, bawaan):
    return json.loads(p.read_text("utf-8")) if p.exists() else bawaan


def bersih(x):
    if isinstance(x, dict):
        return {k: bersih(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [bersih(v) for v in x]
    if hasattr(x, "item"):
        x = x.item()
    if isinstance(x, float):
        return round(x, 6) if math.isfinite(x) else None
    return x


def tulis(p, isi):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(bersih(isi), ensure_ascii=False, indent=1, allow_nan=False), "utf-8")


def ambil_fundamental(saham, umur_hari, jeda):
    """Laporan keuangan jarang berubah, jadi disimpan dan hanya diperbarui berkala."""
    arsip = baca(ARSIP, {})
    batas = datetime.now(timezone.utc) - timedelta(days=umur_hari)
    gagal = 0
    for k in saham:
        if k in arsip and arsip[k].get("versi") == ambil_data.VERSI and datetime.fromisoformat(arsip[k]["diambil"]) > batas:
            continue
        try:
            arsip[k] = ambil_data.fundamental(k + ".JK")
            gagal = 0
        except Exception as e:  # satu emiten gagal tidak boleh menghentikan yang lain
            print(f"{k}: laporan keuangan gagal diambil ({type(e).__name__}: {e})")
            gagal += 1
            if gagal >= 6:
                print("Yahoo tampaknya membatasi akses, sisanya dicoba lagi pada jadwal berikutnya.")
                break
        time.sleep(jeda)
    tulis(ARSIP, arsip)
    return arsip


def perbarui_jejak(jejak, data, cfg):
    """Menilai rencana lama dengan harga yang benar-benar terjadi (simulasi tanpa uang)."""
    for j in jejak:
        d = data.get(j["kode"])
        if j.get("hasil") or d is None:
            continue
        sesudah = d[d.index > j["tgl"]]
        if len(sesudah):
            j.update(analisa.simulasi(j, sesudah.iloc[0], cfg["biaya_beli"], cfg["biaya_jual"]))
            j["tgl_hasil"] = str(sesudah.index[0].date())
    return jejak


def jalan(sekarang=None, paksa=False, jeda=1.5):
    sekarang = sekarang or datetime.now(WIB)
    cfg = json.loads((AKAR / "config.json").read_text("utf-8"))
    kred = kunci.kredensial()
    kunci.buka(WEB, DATA, kred, kunci.kredensial("_LAMA"))
    saham = cfg["saham"]
    pegang = [k.strip().upper().removesuffix(".JK") for k in os.environ.get("PEGANGAN", "").split(",") if k.strip()]
    mentah = ambil_data.harga([k + ".JK" for k in dict.fromkeys(saham + pegang)] + ["^JKSE", "IDR=X"])
    # Sebelum bursa tutup, bar hari ini belum lengkap dan tidak boleh dipakai.
    if (sekarang.hour, sekarang.minute) < (16, 30):
        hari_ini = str(sekarang.date())
        mentah = {k: v[v.index < hari_ini] for k, v in mentah.items()}
    if "^JKSE" not in mentah or "IDR=X" not in mentah:
        raise RuntimeError("Data IHSG atau kurs tidak tersedia dari Yahoo")
    ihsg = analisa.indikator(mentah["^JKSE"])
    # Data IHSG di Yahoo kadang telat sehari, jadi tanggal acuan diambil dari mayoritas saham.
    akhir = [mentah[k + ".JK"].index[-1] for k in saham if len(mentah.get(k + ".JK", ()))]
    if not akhir:
        raise RuntimeError("Tidak ada harga saham yang terbaca dari Yahoo")
    tgl = max(set(akhir), key=lambda t: (akhir.count(t), t))
    data = {}
    for k in dict.fromkeys(saham + pegang):
        df = mentah.get(k + ".JK")
        if df is not None and len(df) >= 60 and df.index[-1] == tgl:
            data[k] = analisa.indikator(df)
    pilihan = {k: data[k] for k in saham if k in data}
    if len(pilihan) < 0.6 * len(saham):
        raise RuntimeError(f"Hanya {len(pilihan)} dari {len(saham)} saham yang datanya terbaru")

    lama = baca(DATA / "hasil.json", {})
    baru = lama.get("tanggal") != str(tgl.date())
    fund = ambil_fundamental(saham, cfg["umur_fundamental_hari"], jeda)
    fx = mentah["IDR=X"]["Close"]

    pasar = analisa.pasar(ihsg)
    daftar, harian, ukuran = [], [], {}
    for k, d in pilihan.items():
        a, f = d.iloc[-1], fund.get(k)
        ukuran[k] = risiko.ukur_harga(d)
        s = {"kode": k, "nama": f["nama"] if f else k, "sektor": f["sektor"] if f else "",
             "harga": float(a["Close"]), "ubah": float(a["Close"] / d["Close"].iloc[-2] - 1),
             "peringatan": analisa.peringatan(d), "dividen": float(a["Dividen"]) or None, "panjang": None, "menengah": None}
        w = analisa.nilai_wajar(f, d, fx, cfg["panjang"]) if f else None
        if w:
            s.update(per=w["per"], pbv=w["pbv"], laporan=f["neraca_akhir"]["tgl"])
            s["panjang"] = analisa.panjang(f, w, s["harga"], cfg["panjang"])
            s["menengah"] = analisa.menengah(f, w, d, cfg["menengah"], cfg["harian"]["nilai_transaksi_min"])
            s["panjang"]["risiko"] = risiko.panjang(ukuran[k], f, w["ttm"], s["panjang"])
            s["menengah"]["risiko"] = risiko.menengah(ukuran[k], f, w["ttm"], s["menengah"], pasar["kondisi"])
        daftar.append(s)
        r = analisa.sinyal_harian(d, cfg["harian"])
        if r and r[-1]["tgl"] == tgl:
            harian.append({**r[-1], "tgl": str(tgl.date()), "kode": k, "nama": s["nama"]})
    harian = sorted(harian, key=lambda r: (-r["skor"], r["kode"]))[:cfg["harian"]["maks_saham"]]

    jejak = perbarui_jejak(baca(DATA / "jejak.json", []), data, cfg)
    sudah = {(j["tgl"], j["kode"]) for j in jejak}
    jejak += [dict(r) for r in harian if (r["tgl"], r["kode"]) not in sudah]
    tulis(DATA / "jejak.json", jejak[-600:])
    uji = analisa.uji_historis(pilihan, cfg["harian"], cfg["biaya_beli"], cfg["biaya_jual"])
    for r in harian:
        r["risiko"] = risiko.harian(ukuran[r["kode"]], r, uji, pasar["kondisi"])

    hasil = {
        "tanggal": str(tgl.date()), "tanggal_teks": f"{tgl.day} {BULAN[tgl.month - 1]} {tgl.year}",
        "dibuat": sekarang.isoformat(timespec="minutes"), "pasar": pasar,
        "uji_harian": uji,
        "jejak": analisa.ringkas([j for j in jejak if j.get("hasil")]),
        "harian": harian, "saham": daftar, "biaya": [cfg["biaya_beli"], cfg["biaya_jual"]],
        "tidak_terbaca": [k for k in saham if k not in pilihan],
        "tanpa_laporan": [s["kode"] for s in daftar if not s["panjang"]],
    }
    tulis(DATA / "hasil.json", hasil)
    print(f"Selesai: {len(daftar)} saham, data {hasil['tanggal']}, {len(harian)} rencana harian")

    # Bagian di bawah ini pelengkap: gangguan pada salah satunya tidak boleh menahan yang lain.
    try:
        grafik.tulis(GRAFIK, "saham", grafik.susun({k: d["Close"] for k, d in pilihan.items()}))
    except Exception as e:
        print(f"::warning title=Grafik::Grafik saham tidak dibuat ({type(e).__name__}: {e})")
    try:
        dana, nab, banding = reksadana.jalan(mentah["^JKSE"]["Close"])
        dana = bersih(dana)
        tulis(DATA / "reksadana.json", dana)
        grafik.tulis(GRAFIK, "reksadana", grafik.susun({**nab, **{f"indeks-{k}": v for k, v in banding.items()}, "ihsg": mentah["^JKSE"]["Close"]}))
    except Exception as e:
        dana = None
        print(f"::warning title=Reksa dana::Data reksa dana tidak diperbarui ({type(e).__name__}: {e})")
    try:
        logam, deret = emas.jalan(cfg, dana and dana["makro"])
        logam = bersih(logam)
        tulis(DATA / "emas.json", logam)
        grafik.tulis(GRAFIK, "emas", grafik.susun(deret, tahun=None))
    except Exception as e:
        logam = None
        print(f"::warning title=Emas::Data emas tidak diperbarui ({type(e).__name__}: {e})")

    try:
        koin, deret = kripto.jalan(cfg)
        koin = bersih(koin)
        tulis(DATA / "kripto.json", koin)
        grafik.tulis(GRAFIK, "kripto", grafik.susun(deret, tahun=None))
    except Exception as e:
        koin = None
        print(f"::warning title=Kripto::Data kripto tidak diperbarui ({type(e).__name__}: {e})")

    kunci.terbitkan(WEB, DATA, kred)
    if baru or paksa:
        pg = [{"kode": k, "harga": float(data[k]["Close"].iloc[-1]) if k in data else None,
               "dividen": float(data[k]["Dividen"].iloc[-1]) if k in data else 0,
               "peringatan": analisa.peringatan(data[k]) if k in data else []} for k in pegang]
        kirim_telegram.kirim(kirim_telegram.susun(bersih(hasil), pg, os.environ.get("URL_WEB", ""), logam, dana, koin))
    else:
        print("Tidak ada data bursa baru (hari libur), pesan tidak dikirim.")
    return hasil


if __name__ == "__main__":
    try:
        jalan(paksa=os.environ.get("PAKSA") == "ya")
    except Exception as e:
        traceback.print_exc()
        print(f"::error title=Analisa gagal::{type(e).__name__}: {e}")
        kirim_telegram.kirim("Radar Saham gagal memperbarui data hari ini. Rekomendasi di web app masih yang lama. Cek tab Actions di GitHub.")
        sys.exit(1)
