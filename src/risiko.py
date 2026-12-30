"""Tingkat risiko per saham dan per jangka waktu. Tiap faktor bernilai 0 (rendah), 1 (sedang), 2 (tinggi).
Batasnya angka tetap, bukan peringkat, supaya saat pasar bergejolak semua saham memang bisa jadi berisiko tinggi."""


def _tingkat(x, sedang, tinggi):
    return 0 if x < sedang else 1 if x < tinggi else 2


def _pct(x, d=0):
    return f"{x * 100:.{d}f}%".replace(".", ",")


def _jatuh(c):
    """Penurunan terdalam dari puncak ke dasar."""
    return float(-(c / c.cummax() - 1).min())


def ukur_harga(d):
    c = d["Close"]
    return {"gejolak": float(c.pct_change().iloc[-250:].std() * 252 ** 0.5), "jatuh1": _jatuh(c.iloc[-250:]),
            "jatuh3": _jatuh(c.iloc[-750:]), "transaksi": float(d["nilai20"].iloc[-1]),
            "atr": float(d["atr"].iloc[-1] / c.iloc[-1])}


def _f(nama, nilai, poin):
    return {"nama": nama, "nilai": nilai, "poin": poin}


def _gejolak(u):
    return _f("Gejolak harga setahun", _pct(u["gejolak"]), _tingkat(u["gejolak"], 0.30, 0.45))


def _likuid(u):
    m = u["transaksi"] / 1e9
    return _f("Transaksi per hari", f"Rp{m:.0f} M", 0 if m >= 100 else 1 if m >= 25 else 2)


def _laba(f, ttm):
    """Penurunan laba tahunan terburuk, termasuk 12 bulan terakhir dibanding tahun buku terakhir."""
    l = [t["laba"] for t in f["tahunan"]] + [ttm]
    if len(l) < 3:
        return None
    if min(l) <= 0:
        return _f("Kestabilan laba", "pernah rugi", 2)
    turun = max(0, max(1 - b / a for a, b in zip(l, l[1:])))
    return _f("Kestabilan laba", f"pernah turun {_pct(turun)}" if turun > 0.005 else "selalu naik", _tingkat(turun, 0.10, 0.30))


def _pasar(kondisi):
    return _f("Kondisi IHSG", kondisi, {"mendukung": 0, "campuran": 1}.get(kondisi, 2))


def _simpul(faktor, paling_rendah=0):
    faktor = [x for x in faktor if x]
    if len(faktor) < 3:
        return None
    rasio = sum(x["poin"] for x in faktor) / (2 * len(faktor))
    t = 0 if rasio < 0.34 else 1 if rasio < 0.60 else 2
    # Faktor yang tinggi tidak boleh tertutup oleh faktor lain yang bagus: satu saja sudah bukan Low, tiga pasti High.
    tinggi = sum(x["poin"] == 2 for x in faktor)
    t = max(t, 2 if tinggi >= 3 else 1 if tinggi else 0)
    return {"tingkat": ("low", "medium", "high")[max(t, paling_rendah)], "faktor": faktor}


def panjang(u, f, ttm, p):
    n = f["neraca_akhir"]
    ek = n["ekuitas"]
    if p["bank"]:
        modal = _f("Modal bank (ekuitas/aset)", _pct(ek / n["aset"], 1), 0 if ek / n["aset"] >= 0.15 else 1 if ek / n["aset"] >= 0.10 else 2) if n["aset"] else None
    elif ek <= 0:
        modal = _f("Utang/ekuitas", "ekuitas negatif", 2)
    else:
        modal = _f("Utang/ekuitas", f"{n['utang'] / ek:.1f}x".replace(".", ","), _tingkat(n["utang"] / ek, 0.5, 1.0)) if n["utang"] is not None else None
    return _simpul([
        modal, _laba(f, ttm),
        _f("Penurunan terdalam 3 tahun", _pct(u["jatuh3"]), _tingkat(u["jatuh3"], 0.35, 0.55)),
        _gejolak(u), _likuid(u),
        _f("Bergantung harga komoditas", "ya" if p["siklikal"] else "tidak", 2 if p["siklikal"] else 0),
        _f("Kepastian nilai wajar", "taksiran berjauhan" if p["taksiran_berjauhan"] else "taksiran searah", 2 if p["taksiran_berjauhan"] else 0) if p["nilai_wajar"] else
        _f("Kepastian nilai wajar", "tidak bisa dihitung", 2)])


def menengah(u, f, ttm, m, kondisi):
    rugi = 1 - m["cut_loss"] / m["masuk"][1]
    return _simpul([
        _gejolak(u), _f("Penurunan terdalam setahun", _pct(u["jatuh1"]), _tingkat(u["jatuh1"], 0.25, 0.45)),
        _f("Rugi bila kena batas rugi", _pct(rugi, 1), _tingkat(rugi, 0.06, 0.10)),
        _laba(f, ttm), _likuid(u), _pasar(kondisi)])


def harian(u, r, uji, kondisi):
    """Transaksi harian tidak pernah Low risk, dan High risk selama aturannya belum terbukti untung."""
    rugi = 1 - r["cut_loss"] / r["masuk"][1]
    rata = uji.get("rata_bersih")
    buruk = rata is None or rata <= 0
    teks = "belum ada transaksi" if rata is None else f"rata-rata {rata * 100:+.2f}%".replace(".", ",")
    return _simpul([
        _f("Hasil uji aturan harian", teks, 2 if buruk else 0),
        _f("Gerak harga harian", _pct(u["atr"], 1), _tingkat(u["atr"], 0.025, 0.04)),
        _f("Rugi bila kena cut loss", _pct(rugi, 1), _tingkat(rugi, 0.02, 0.035)),
        _likuid(u), _pasar(kondisi)], paling_rendah=2 if buruk else 1)
