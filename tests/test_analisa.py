"""Jalankan: python -m pytest tests   (tanpa internet, semua data buatan)"""
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import ambil_data, analisa, emas, kirim_telegram, kripto, kunci, main, reksadana, risiko, grafik  # noqa: E401,E402

CFG = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())


def test_fraksi_harga():
    assert [analisa.fraksi(x) for x in (199, 200, 499, 500, 1995, 2000, 4990, 5000)] == [1, 2, 2, 5, 5, 10, 10, 25]
    assert analisa.bulat(1513) == 1510 and analisa.bulat(9120) == 9100 and analisa.bulat(2000) == 2000


R = {"masuk": [1500, 1515], "target": 1560, "cut_loss": 1480}


@pytest.mark.parametrize("bar,hasil,isi,keluar", [
    ((1510, 1570, 1500, 1550), "target", 1510, 1560),
    ((1510, 1570, 1480, 1550), "cut loss", 1510, 1480),   # dua-duanya kena: ambil yang buruk
    ((1530, 1570, 1510, 1540), "tutup hari", 1515, 1540),  # puncak bisa terjadi sebelum terisi
    ((1530, 1570, 1510, 1565), "target", 1515, 1560),
    ((1530, 1570, 1520, 1565), "batal", None, None),
    ((1475, 1570, 1470, 1565), "batal", None, None),
])
def test_simulasi(bar, hasil, isi, keluar):
    x = analisa.simulasi(R, pd.Series(dict(zip(("Open", "High", "Low", "Close"), bar))))
    assert x["hasil"] == hasil and x.get("isi") == isi and x.get("keluar") == keluar
    if isi:
        assert x["bersih"] == pytest.approx(keluar * .9975 / (isi * 1.0015) - 1)


def _datar(harga=1000.0, split=None):
    idx = pd.bdate_range("2021-12-01", "2026-12-30")
    df = pd.DataFrame({k: harga for k in ("Open", "High", "Low", "Close")}, index=idx)
    df["Volume"], df["Split"], df["Dividen"] = 1e7, 0.0, 0.0
    if split:
        df.loc[split, "Split"] = 2.0
    return df


def _fund(mu="IDR", **ubah):
    k = 1 if mu == "IDR" else 1 / 16000
    th = [{"tgl": f"{y}-12-31", "laba": n * 1e9 * k, "pendapatan": 1e12 * k, "ekuitas": 500e9 * k, "utang": 100e9 * k,
           "aset": 800e9 * k, "saham": 1e9, "kas_operasi": 120e9 * k} for y, n in ((2022, 80), (2023, 90), (2024, 95), (2025, 100))]
    q = [{"tgl": t, "laba": n * 1e9 * k} for t, n in (("2025-09-30", 20), ("2025-12-31", 25), ("2026-03-31", 25), ("2026-06-30", 25), ("2026-09-30", 30))]
    return {"nama": "Uji", "sektor": "Industrials", "industri": "", "mata_uang": mu, "jumlah_saham": 1e9, "tahunan": th,
            "kuartal": q, "neraca_akhir": {"tgl": "2026-09-30", "ekuitas": 550e9 * k, "utang": 110e9 * k, "aset": 850e9 * k}} | ubah


FX = pd.Series(16000.0, index=pd.bdate_range("2021-12-01", "2026-12-30"))


def test_nilai_wajar_hitungan_tangan():
    w = analisa.nilai_wajar(_fund(), _datar(), FX, CFG["panjang"])
    # Laba 4 kuartal = 25+25+25+30 = 105 M -> EPS 105; ekuitas 550 M -> BVPS 550
    assert w["roe"] == pytest.approx(105 / 550) and w["per"] == pytest.approx(1000 / 105)
    per = np.median([1000 / x for x in (80, 90, 95, 100)])
    roe = np.mean([.16, .18, .19, .20])
    assert w["rinci"]["PER historis"] == pytest.approx(per * 105)
    assert w["rinci"]["PBV historis"] == pytest.approx(2 * 550)
    assert w["rinci"]["ROE terhadap biaya modal"] == pytest.approx((roe - .05) / .08 * 550)


def test_laporan_dolar_sama_dengan_rupiah():
    a, b = (analisa.nilai_wajar(_fund(m), _datar(), FX, CFG["panjang"]) for m in ("IDR", "USD"))
    assert a["nilai"] == pytest.approx(b["nilai"]) and a["per"] == pytest.approx(b["per"])


def test_stock_split_tidak_mengubah_valuasi():
    f = _fund(jumlah_saham=2e9)  # split 1:2 pada 2026, jumlah saham lama masih 1 miliar
    w = analisa.nilai_wajar(f, _datar(500.0, pd.Timestamp("2026-06-01")), FX, CFG["panjang"])
    a = analisa.nilai_wajar(_fund(), _datar(), FX, CFG["panjang"])
    assert w["nilai"] == pytest.approx(a["nilai"] / 2) and w["per_median"] == pytest.approx(a["per_median"])


def test_mata_uang_tak_dikenal_tidak_ditebak():
    assert analisa.nilai_wajar(_fund(mata_uang=None), _datar(), FX, CFG["panjang"]) is None


def test_kas_operasi_metode_langsung():
    k = pd.Timestamp("2025-12-31")
    assert ambil_data._kas_operasi(pd.DataFrame({k: {"CashFlowsfromusedinOperatingActivitiesDirect": 7.0}}), k) == 7
    assert ambil_data._kas_operasi(pd.DataFrame({k: {"FreeCashFlow": 5.0, "CapitalExpenditure": -3.0}}), k) == 8
    assert ambil_data._kas_operasi(pd.DataFrame({k: {"FreeCashFlow": 5.0}}), k) is None


def test_kuartal_pembanding_hilang():
    q = lambda *l: [{"tgl": t, "laba": n * 1e9} for t, n in zip(("2025-06-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"), l)]
    y = analisa._yoy_kuartal(_fund(kuartal=q(20, 25, 25, 25, 30)))
    assert y["yoy"] == pytest.approx(.25) and y["naik"] and y["teks"] == "Q2 2026 25%, 12 bulan 5%"
    assert not analisa._yoy_kuartal(_fund(kuartal=q(20, 25, 25, 25, 10)))["naik"], "kuartal terbaru anjlok"
    assert analisa._yoy_kuartal(_fund())["teks"] == "Q3 2026 50%"


def test_status_panjang():
    df = _datar()
    w = analisa.nilai_wajar(_fund(), df, FX, CFG["panjang"])
    nilai = lambda f, h: analisa.panjang(f, w, h, CFG["panjang"])["status"]
    assert nilai(_fund(), 700) == "lolos" and nilai(_fund(), 1000) == "pantau"
    f = _fund(); f["neraca_akhir"]["utang"] = 900e9
    assert nilai(f, 700) == "gugur"
    f = _fund(); f["neraca_akhir"]["utang"] = None
    assert nilai(f, 700) == "data kurang"


def pasar_acak(n, benih, awal=2000):
    g = np.random.default_rng(benih)
    idx = pd.bdate_range(end="2026-12-30", periods=n)
    c = awal * np.exp(np.cumsum(g.normal(.0006, .02, n)))
    o = np.r_[awal, c[:-1]] * np.exp(g.normal(0, .005, n))
    h, l = np.maximum(o, c) * (1 + abs(g.normal(0, .008, n))), np.minimum(o, c) * (1 - abs(g.normal(0, .008, n)))
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": g.lognormal(17, .6, n), "Split": 0.0, "Dividen": 0.0}, index=idx)


def test_sinyal_tidak_mengintip_masa_depan():
    df = pasar_acak(900, 3)
    penuh = {r["tgl"]: r for r in analisa.sinyal_harian(analisa.indikator(df), CFG["harian"])}
    assert len(penuh) > 5
    for t in list(penuh)[-5:]:
        potong = analisa.sinyal_harian(analisa.indikator(df.loc[:t]), CFG["harian"])[-1]
        assert potong == penuh[t]
        assert potong["cut_loss"] < potong["masuk"][0] <= potong["masuk"][1] < potong["target"]


class TickerPalsu:
    ticker = "UJI"
    def __init__(self, s): self.b = sum(map(ord, s))
    def get_info(self): return {"longName": f"PT Uji {self.b}", "sector": "Industrials", "financialCurrency": "IDR", "sharesOutstanding": 1e9}
    def _t(self, freq, d):
        kol = pd.to_datetime(["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30"] if freq == "quarterly" else ["2025-12-31", "2024-12-31", "2023-12-31", "2022-12-31"])
        return pd.DataFrame({k: {a: b * .95 ** i for a, b in d.items()} for i, k in enumerate(kol)})
    def get_income_stmt(self, freq="yearly"): return self._t(freq, {"NetIncome": (55e9 if freq == "quarterly" else 200e9) * (1 + self.b % 5 / 5), "TotalRevenue": 1e12})
    def get_balance_sheet(self, freq="yearly"): return self._t(freq, {"StockholdersEquity": 1e12, "TotalDebt": 3e11, "TotalAssets": 2e12, "OrdinarySharesNumber": 1e9})
    def get_cash_flow(self, freq="yearly"): return self._t("yearly", {"OperatingCashFlow": 2e11})


@pytest.fixture
def lingkungan(monkeypatch, tmp_path):
    def unduh(simbol, **_):
        b = {}
        for s in simbol:
            d = pasar_acak(1250, sum(map(ord, s)), 16000 if s == "IDR=X" else 2000).rename(columns={"Split": "Stock Splits", "Dividen": "Dividends"})
            d.index = d.index.tz_localize("Asia/Jakarta"); b[s] = d
        return pd.concat(b, axis=1)
    monkeypatch.setattr(ambil_data.yf, "download", unduh)
    monkeypatch.setattr(ambil_data.yf, "Ticker", TickerPalsu)
    monkeypatch.setattr(main, "WEB", tmp_path / "situs"); monkeypatch.setattr(main, "DATA", tmp_path / "web"); monkeypatch.setattr(main, "ARSIP", tmp_path / "f.json"); monkeypatch.setattr(main, "GRAFIK", tmp_path / "web/grafik")
    monkeypatch.setattr(kripto, "_opsional", lambda *a, **k: None)
    monkeypatch.setattr(reksadana, "unduh", lambda t: _dataset(tmp_path / "rd"))
    pesan = []
    monkeypatch.setattr(kirim_telegram, "kirim", pesan.append)
    monkeypatch.setenv("PEGANGAN", "bbca, ZZZZ.JK")
    return tmp_path, pesan


def test_alur_lengkap(lingkungan, capsys):
    tmp, pesan = lingkungan
    sore = datetime(2026, 12, 30, 18, 17, tzinfo=main.WIB)
    h = main.jalan(sore, jeda=0)
    assert h["tanggal"] == "2026-12-30" and len(h["saham"]) == 45 and not h["tanpa_laporan"] and all(s[k]["risiko"]["tingkat"] in ("low", "medium", "high") for s in h["saham"] for k in ("panjang", "menengah"))
    assert len(pesan) == 1 and "BBCA" in pesan[0] and "<b>Emas</b>" in pesan[0] and (tmp / "web/emas.json").exists() and len(pesan[0]) < 4000
    main.jalan(sore, jeda=0)
    assert len(pesan) == 1, "data yang sama tidak dikirim dua kali"
    j = json.loads((tmp / "web/jejak.json").read_text())
    assert "<b>Reksa dana</b>" in pesan[0] and {p.stem for p in (tmp / "web/grafik").iterdir()} == {"saham", "reksadana", "emas", "kripto"}
    assert json.loads((tmp / "web/emas.json").read_text())["faktor"][-1]["nilai"].startswith("7,00%"), "BI Rate otomatis"
    assert len(j) == len({(x["tgl"], x["kode"]) for x in j})
    assert "ZZZZ" not in capsys.readouterr().out and "ZZZZ" not in (tmp / "situs/data/hasil.json").read_text()


def test_bar_belum_tutup_dibuang(lingkungan):
    assert main.jalan(datetime(2026, 12, 30, 11, 0, tzinfo=main.WIB), jeda=0)["tanggal"] == "2026-12-29"


def test_token_tidak_bocor(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "RAHASIA123")
    def gagal(url, **_): raise kirim_telegram.requests.ConnectionError(url)
    monkeypatch.setattr(kirim_telegram.requests, "post", gagal)
    with pytest.raises(RuntimeError) as x:
        kirim_telegram._panggil("getMe")
    assert "RAHASIA123" not in str(x.value)


@pytest.mark.parametrize("chat,tolak,pesan_masuk,isi_log,terkirim_ke", [
    ("", None, [555], "belum diisi. Chat ID yang benar sudah dikirim oleh bot @ujibot", [555]),
    ("", None, [], "Kirim halo ke @ujibot", []),
    ("@ujibot", None, [555], "harus angka", [555]),
    ("99", None, [555], "nomor bot", [555]),
    ("777", "Bad Request: chat not found", [555], "chat not found", [555]),
    ("777", "Bad Request: can't parse entities", [555], "can't parse", []),
    ("555", None, [555], "Pesan terkirim", [555]),
])
def test_kirim_tidak_pernah_menggagalkan(monkeypatch, capsys, chat, tolak, pesan_masuk, isi_log, terkirim_ke):
    monkeypatch.setenv("TELEGRAM_TOKEN", "99:RAHASIA"); monkeypatch.setenv("TELEGRAM_CHAT_ID", chat)
    ke = []
    def palsu(metode, **isi):
        if metode == "getMe": return {"username": "ujibot"}
        if metode == "getUpdates": return [{"message": {"chat": {"id": i}}} for i in pesan_masuk] + [{"my_chat_member": {}}]
        if tolak and str(isi["chat_id"]) == chat: raise RuntimeError(f"Telegram menolak: {tolak}")
        ke.append(isi["chat_id"] if isinstance(isi["chat_id"], int) else int(isi["chat_id"]))
    monkeypatch.setattr(kirim_telegram, "_panggil", palsu)
    assert kirim_telegram.kirim("halo") is (isi_log == "Pesan terkirim")
    log = capsys.readouterr().out
    assert isi_log in log and "RAHASIA" not in log and ke == terkirim_ke


def test_ex_dividen_bukan_pelemahan():
    df = _datar(3060.0)
    df.iloc[-1, :4] = 2870.0  # turun 190 (6,2%)
    assert analisa.peringatan(analisa.indikator(df)), "tanpa dividen: memang harus diperingatkan"
    df.loc[df.index[-1], "Dividen"] = 190.0
    assert not analisa.peringatan(analisa.indikator(df))
    df.loc[df.index[-1], "Close"] = 2600.0  # turun jauh melebihi dividen
    assert analisa.peringatan(analisa.indikator(df))


def test_kas_12_bulan_negatif_menggugurkan():
    w = analisa.nilai_wajar(_fund(), _datar(), FX, CFG["panjang"])
    nilai = lambda k: analisa.panjang(_fund(kas_12_bulan=k), w, 700, CFG["panjang"])
    assert nilai([-1e9, "2026-09-30"])["status"] == "gugur" and nilai([1e9, "2026-09-30"])["status"] == "lolos"
    assert nilai(None)["status"] == "lolos" and nilai(None)["kas_belum_dicek"]
    assert nilai([-1e9, "2025-12-31"])["kas_belum_dicek"], "sama dengan data tahunan, bukan data baru"


def test_ambil_kas_12_bulan():
    kol = pd.to_datetime(["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"])
    q = pd.DataFrame({k: {"OperatingCashFlow": v} for k, v in zip(kol, (4.0, -3.0, -5.0, 1.0))})
    class T:
        ticker = "UJI"
        def __init__(self, a, q): self.a, self.q = a, q
        def get_cash_flow(self, freq): return self.a if freq == "trailing" else self.q
    assert ambil_data._kas_12_bulan(T(pd.DataFrame(), q)) == [-3.0, "2026-09-30"]
    assert ambil_data._kas_12_bulan(T(q[[kol[3]]], q)) == [1.0, "2026-09-30"]
    assert ambil_data._kas_12_bulan(T(pd.DataFrame(), q.iloc[:, 1:])) is None
    assert ambil_data._kas_12_bulan(T(None, q)) is None


def _makro(n=6000, benih=5):
    return {emas.SIMBOL[k]: pasar_acak(n, benih + i, a) for i, (k, a) in enumerate((("emas", 400), ("kurs", 9000), ("dolar", 100), ("bunga", 4), ("vix", 18), ("ihsg", 1000)))}


def test_emas_harga_per_gram_dan_impas():
    m = {s: _datar(h) for s, h in ((emas.SIMBOL["emas"], 3110.34768), (emas.SIMBOL["kurs"], 18000.0), (emas.SIMBOL["dolar"], 100.0), (emas.SIMBOL["bunga"], 4.0))}
    h = emas.nilai(emas.gabung(m), emas.BAWAAN)
    assert h["gram"] == pytest.approx(1_800_000) and h["produk"]["impas"] == pytest.approx(0.14437, abs=1e-5)
    r = h["riwayat"]["1 tahun"]["semua"]
    assert r["tengah"] == pytest.approx(0) and r["naik"] == 0 and r["balik_modal"] == 0


def test_emas_arah_faktor():
    idx = pd.bdate_range("2024-01-01", periods=600)
    naik, turun = np.linspace(100, 200, 600), np.linspace(200, 100, 600)
    def skor(e, k, dl, b):
        d = pd.DataFrame({"emas": e, "kurs": k, "dolar": dl, "bunga": b / 40, "vix": 15.0, "ihsg": 1.0}, index=idx)
        return emas.faktor(d).iloc[-1]
    assert skor(naik, naik, turun, turun)["skor"] == 4 and skor(turun, turun, naik, naik)["skor"] == -4
    x = skor(turun, naik, naik, naik)
    assert (x["tren"], x["dolar"], x["bunga"], x["rupiah"], emas.kelompok(x["skor"])) == (-1, -1, -1, 1, "menekan")


def test_emas_tidak_mengintip_dan_kurs_salah_dibuang():
    d = emas.gabung(_makro())
    f = emas.faktor(d)
    for t in (f.index[500], f.index[3000]):
        assert (emas.faktor(d.loc[:t]).iloc[-1] == f.loc[t]).all()
    s = pd.Series(15000.0, index=pd.bdate_range("2024-01-01", periods=50)); s.iloc[20] = 1500.0
    assert len(emas.bersihkan(s)) == 49


def test_gangguan_emas_tidak_menahan_saham(lingkungan, monkeypatch, capsys):
    tmp, pesan = lingkungan
    def rusak(*_): raise ValueError("uji")
    monkeypatch.setattr(emas, "jalan", rusak)
    monkeypatch.setattr(reksadana, "unduh", rusak)
    monkeypatch.setattr(kripto, "jalan", rusak)
    main.jalan(datetime(2026, 12, 30, 18, 17, tzinfo=main.WIB), jeda=0)
    assert len(pesan) == 1 and "<b>Emas</b>" not in pesan[0] and "Reksa dana" not in pesan[0]
    log = capsys.readouterr().out
    assert "title=Emas" in log and "title=Reksa dana" in log and "title=Kripto" in log


U = {"gejolak": .20, "jatuh1": .10, "jatuh3": .20, "transaksi": 500e9, "atr": .015}
UB = {"gejolak": .60, "jatuh1": .60, "jatuh3": .70, "transaksi": 12e9, "atr": .05}
P = {"bank": False, "siklikal": False, "taksiran_berjauhan": False, "nilai_wajar": 1400}


def test_risiko_panjang():
    assert risiko.panjang(U, _fund(), 105e9, P)["tingkat"] == "low"
    f = _fund(); f["neraca_akhir"]["utang"] = 900e9
    assert risiko.panjang(UB, f, 20e9, {**P, "siklikal": True, "taksiran_berjauhan": True})["tingkat"] == "high"
    # dua faktor tinggi tidak boleh tertutup faktor lain yang bagus
    assert risiko.panjang(U, _fund(), 105e9, {**P, "siklikal": True, "taksiran_berjauhan": True})["tingkat"] == "medium"
    f["neraca_akhir"]["ekuitas"] = -1.0
    assert risiko.panjang(U, f, 105e9, P)["faktor"][0]["poin"] == 2


def test_risiko_laba():
    assert risiko._laba(_fund(), 105e9)["poin"] == 0
    assert risiko._laba(_fund(), 60e9)["nilai"] == "pernah turun 40%" and risiko._laba(_fund(), -1)["poin"] == 2


def test_risiko_harian_tidak_pernah_low():
    r = {"masuk": [1500, 1515], "cut_loss": 1490}
    assert risiko.harian(U, r, {"rata_bersih": -.01}, "mendukung")["tingkat"] == "high"
    assert risiko.harian(U, r, {}, "mendukung")["tingkat"] == "high"
    assert risiko.harian(U, r, {"rata_bersih": .01}, "mendukung")["tingkat"] == "medium"


def test_risiko_menengah_dan_penurunan_terdalam():
    m = {"masuk": [980, 1000], "cut_loss": 950}
    assert risiko.menengah(U, _fund(), 105e9, m, "mendukung")["tingkat"] == "low"
    assert risiko.menengah(UB, _fund(), 105e9, {**m, "cut_loss": 880}, "lemah")["tingkat"] == "high"
    assert risiko._jatuh(pd.Series([100, 200, 120, 180.0])) == pytest.approx(.4)


def _dataset(akar):
    for d in ("bibit/funds", "bibit/nav", "macro", "benchmarks"):
        (akar / d).mkdir(parents=True, exist_ok=True)
    idx = pd.bdate_range("2019-01-01", "2026-12-29")
    bln = pd.period_range("2020-01", "2026-10", freq="M").astype(str)
    pd.DataFrame({"date": ["2026-11-18", "2026-12-20"], "rate": [6, 7]}).to_csv(akar / "macro/bi-rate.csv", index=False)
    pd.DataFrame({"month": bln, "yoy_percent": 3.0}).to_csv(akar / "macro/inflation.csv", index=False)
    pd.DataFrame({"month": bln, "1m": 5.0}).to_csv(akar / "macro/deposit-rates.csv", index=False)
    for n in reksadana.INDEKS.values():
        pd.DataFrame({"date": idx, "value": np.linspace(1000, 1500, len(idx))}).to_csv(akar / f"benchmarks/{n}.csv", index=False)
    def dana(kode, jenis, tahunan, **ubah):
        f = {"symbol": kode, "name": f"Dana {kode}", "type": jenis, "tradeable": 1, "notbuyable": 0, "currency_exchange": {"currency": "IDR"},
             "expenseratio": {"percentage": .01}, "aum": {"value": 1e12}, "investment_manager": {"name": "PT Uji"}, "asset": [], "holding": []} | ubah
        (akar / f"bibit/funds/{kode}.json").write_text(json.dumps(f))
        v = 1000 * (1 + tahunan) ** ((idx - idx[0]).days / 365.25)
        pd.DataFrame({"date": idx, "nav": v, "nav_adjusted": np.nan}).to_csv(akar / f"bibit/nav/{kode}.csv", index=False)
    for i, r in enumerate((.02, .05, .06)):
        dana(f"U{i}", "Pasar Uang", r); dana(f"O{i}", "Obligasi", r); dana(f"S{i}", "Saham", -r, expenseratio={"percentage": .01 * (i + 1)})
    dana("TUTUP", "Saham", .1, tradeable=0); dana("DOLAR", "Saham", .1, currency_exchange={"currency": "USD"})
    (akar / "bibit/funds/RUSAK.json").write_text("{")
    return akar


def test_reksadana(tmp_path):
    h, n, b = reksadana.nilai(_dataset(tmp_path))
    d = {f["id"]: f for f in h["daftar"]}
    assert set(d) == {"U0", "U1", "U2", "O0", "O1", "O2", "S0", "S1", "S2"} and h["makro"]["bi_rate"] == 7
    assert h["makro"]["deposito_1t"] == pytest.approx(.04)  # 5% dipotong pajak 20%
    assert d["U1"]["r1t"] == pytest.approx(.05, abs=2e-4) and d["U1"]["r3t"] == pytest.approx(.05, abs=2e-4)
    assert [d[f"U{i}"]["status"] for i in range(3)] == ["gugur", "lolos", "lolos"]
    assert d["U2"]["risiko"]["tingkat"] == "low" and d["O2"]["risiko"]["tingkat"] == "medium" and d["S0"]["risiko"]["tingkat"] != "low"
    assert d["S2"]["syarat"][0]["lolos"] is False, "biaya 3% di atas batas"
    s = pd.Series([100, 110, 99.0], index=pd.to_datetime(["2023-01-01", "2024-01-01", "2026-12-01"]))
    assert reksadana.ukur(s)["r5t"] is None


def test_grafik_harian_lalu_mingguan():
    idx = pd.bdate_range("2020-01-01", "2026-12-30")
    g = grafik.susun({"A": pd.Series(range(len(idx)), index=idx, dtype=float), "B": pd.Series(1.0, index=idx[-50:])})
    t = pd.to_datetime(g["t"])
    assert t.is_monotonic_increasing and t.is_unique and g["t"][-1] == "2026-12-30" and g["s"]["A"][-1] == len(idx) - 1
    assert (t > "2026-01-05").sum() > 250 and 180 < (t < "2025-12-01").sum() < 230 and g["s"]["B"][0] is None


def test_pesan_dipotong_per_baris():
    x = kirim_telegram.potong("\n".join(["<b>baris</b>"] * 500))
    assert len(x) <= 4000 and x.endswith("</b>")


KRED = {"WEB_USERNAME": "Sinung", "WEB_PASSWORD": "kalimat-uji-panjang"}


def _isi_web(tmp):
    return {str(p.relative_to(tmp / "situs")): p.read_bytes() for p in (tmp / "situs").rglob("*") if p.is_file()}


def test_terkunci_dari_awal_sampai_akhir(lingkungan, monkeypatch):
    tmp, pesan = lingkungan
    monkeypatch.setattr(kunci, "PUTARAN", 1000)
    sore = lambda h: datetime(2026, 12, h, 18, 17, tzinfo=main.WIB)
    main.jalan(sore(30), jeda=0)  # versi lama, belum dikunci
    assert "data/hasil.json" in _isi_web(tmp) and "grafik/emas.json" in _isi_web(tmp)
    (tmp / "situs/data/jejak.json").write_text('[{"tgl": "2020-01-01", "kode": "LAMA", "hasil": "batal"}]')
    for k, v in KRED.items():
        monkeypatch.setenv(k, v)
    main.jalan(sore(30), jeda=0)
    w = _isi_web(tmp)
    assert set(w) == {"data/kunci.json"} | {f"data/{n}.kunci" for n in ("hasil", "jejak", "emas", "reksadana", "kripto")} | {f"grafik/{n}.kunci" for n in ("saham", "emas", "reksadana", "kripto")}
    assert not any(b"BBCA" in v or b"kalimat-uji" in v for v in w.values()), "tidak boleh ada isi yang terbaca"
    assert len(pesan) == 1, "tanggal data lama tetap dikenali setelah dikunci"
    main.jalan(sore(30), jeda=0)
    assert json.loads(_isi_web(tmp)["data/kunci.json"])["garam"] == json.loads(w["data/kunci.json"])["garam"], "perangkat tetap masuk"
    # ganti password sambil mengisi yang lama: catatan simulasi ikut terbawa
    monkeypatch.setenv("WEB_PASSWORD", "password-baru-panjang"); monkeypatch.setenv("WEB_PASSWORD_LAMA", KRED["WEB_PASSWORD"])
    main.jalan(sore(30), jeda=0)
    assert any(j["kode"] == "LAMA" for j in json.loads((tmp / "web/jejak.json").read_text()))
    kepala = json.loads(_isi_web(tmp)["data/kunci.json"])
    assert kunci._coba(kepala, ("sinung", "password-baru-panjang")) and not kunci._coba(kepala, ("sinung", KRED["WEB_PASSWORD"]))


def test_password_lemah_atau_setengah_diisi_ditolak(monkeypatch):
    assert kunci.kredensial() is None
    monkeypatch.setenv("WEB_USERNAME", "a")
    with pytest.raises(RuntimeError): kunci.kredensial()
    monkeypatch.setenv("WEB_PASSWORD", "pendek")
    with pytest.raises(RuntimeError): kunci.kredensial()


def test_password_diganti_tanpa_yang_lama(lingkungan, monkeypatch, capsys):
    tmp, _ = lingkungan
    monkeypatch.setattr(kunci, "PUTARAN", 1000)
    for k, v in KRED.items():
        monkeypatch.setenv(k, v)
    sore = datetime(2026, 12, 30, 18, 17, tzinfo=main.WIB)
    main.jalan(sore, jeda=0)
    monkeypatch.setenv("WEB_PASSWORD", "password-baru-panjang")
    main.jalan(sore, jeda=0)
    assert (tmp / "situs/data/lama/jejak.kunci").exists() and "title=Password" in capsys.readouterr().out


def _makro_datar(idx):
    return {"dolar": pd.Series(100.0, idx), "bunga": pd.Series(4.0, idx)}


def test_kripto_cicil_dan_sekaligus_hitungan_tangan():
    idx = pd.date_range("2016-01-31", "2024-12-31", freq="ME")
    p = pd.Series(100 * 1.02 ** np.arange(len(idx)), index=idx)
    lama, _, sejak = kripto.riwayat(p, pd.Series(0, index=idx))
    assert lama["1 tahun"]["sekaligus"]["tengah"] == pytest.approx(1.02 ** 12 - 1) and sejak == "2016"
    assert lama["1 tahun"]["cicil"]["tengah"] == pytest.approx(np.mean([1.02 ** (12 - i) for i in range(12)]) - 1)
    assert lama["4 tahun"]["sekaligus"]["contoh"] == len(idx) - 48


def test_kripto_risiko_dan_stablecoin():
    idx = pd.date_range("2018-01-01", "2026-12-31")
    s = pd.Series(np.r_[np.linspace(100, 1000, 1500), np.linspace(1000, 100, len(idx) - 1500)], idx)
    h = kripto.nilai("ETH", s, s * 16000, s, _makro_datar(idx))
    assert h["risiko"]["tingkat"] == "high" and h["terdalam"] == pytest.approx(-.9) and h["kondisi"] == "menekan"
    assert [f["arah"] for f in h["faktor"]] == [-1, -1, 0, 0]
    assert len(kripto.nilai("BTC", s, s, s, _makro_datar(idx))["faktor"]) == 3
    u = pd.Series(1.0, idx); u.iloc[-100] = .96
    h = kripto.nilai("USDT", u, u * 18000, s, _makro_datar(idx))
    assert h["kondisi"] is None and h["rp"] == 18000 and h["geser_maks"] == pytest.approx(.04) and h["risiko"]["tingkat"] == "high"


def test_kripto_tidak_mengintip():
    a, b = (pasar_acak(1500, n)["Close"] for n in (8, 9))
    mk = {"dolar": pasar_acak(1500, 10)["Close"], "bunga": pasar_acak(1500, 11)["Close"] / 500}
    f = kripto.faktor(a, b, mk); t = f.index[700]
    assert (kripto.faktor(a.loc[:t], b.loc[:t], {k: v.loc[:t] for k, v in mk.items()}).iloc[-1] == f.loc[t]).all()
