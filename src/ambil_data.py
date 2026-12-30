"""Mengambil harga dan laporan keuangan dari Yahoo Finance (data tertunda, tidak resmi)."""
import logging
import math
import time
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

# Log GitHub bersifat publik: jangan sampai kode saham yang dipegang ikut tercetak.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

KOLOM = ["Open", "High", "Low", "Close", "Volume"]


def _rapikan(df):
    if df is None or df.empty or not set(KOLOM) <= set(df.columns):
        return None
    df = df.copy()
    idx = pd.to_datetime(df.index)
    df.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    df["Split"] = df["Stock Splits"].fillna(0) if "Stock Splits" in df else 0.0
    df["Dividen"] = df["Dividends"].fillna(0) if "Dividends" in df else 0.0
    df = df[KOLOM + ["Split", "Dividen"]].dropna(subset=["Open", "High", "Low", "Close"])
    df = df[(df["Close"] > 0) & (df["Low"] > 0)]
    df["Volume"] = df["Volume"].fillna(0)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df if len(df) else None


def harga(kode_yahoo, coba=3, period="5y"):
    """{simbol: DataFrame harian}. Harga asli, hanya disesuaikan stock split."""
    hasil, sisa = {}, list(kode_yahoo)
    for ke in range(coba):
        if not sisa:
            break
        if ke:
            time.sleep(30 * ke)
        mentah = yf.download(sisa, period=period, interval="1d", group_by="ticker",
                             auto_adjust=False, actions=True, threads=4, progress=False)
        for s in sisa:
            try:
                df = _rapikan(mentah[s])
            except KeyError:
                df = None
            if df is not None:
                hasil[s] = df
        sisa = [s for s in sisa if s not in hasil]
    return hasil


def _angka(tabel, kunci, kolom):
    for k in kunci:
        if k in tabel.index:
            v = tabel.at[k, kolom]
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                return float(v)
    return None


NI = ["NetIncomeCommonStockholders", "NetIncome"]
EK = ["CommonStockEquity", "StockholdersEquity"]


# Emiten Indonesia umumnya melaporkan arus kas metode langsung, yang di Yahoo punya nama kolom sendiri.
KAS = ["OperatingCashFlow", "CashFlowFromContinuingOperatingActivities", "CashFlowsfromusedinOperatingActivitiesDirect"]
VERSI = 3  # naikkan bila isi arsip berubah, supaya arsip lama diambil ulang


def _kas_operasi(kas, kol):
    v = _angka(kas, KAS, kol)
    if v is None:  # arus kas bebas = kas operasi + belanja modal (bernilai negatif)
        bebas, capex = _angka(kas, ["FreeCashFlow"], kol), _angka(kas, ["CapitalExpenditure"], kol)
        v = bebas - capex if bebas is not None and capex is not None else None
    return v


def _kas_12_bulan(t):
    """Kas operasi 12 bulan terakhir: (angka, tanggal), atau None bila Yahoo tidak menyediakannya."""
    try:
        akhir = t.get_cash_flow(freq="trailing")
        for kol in sorted(akhir.columns, reverse=True):
            v = _kas_operasi(akhir, kol)
            if v is not None:
                return [v, str(pd.Timestamp(kol).date())]
        q = t.get_cash_flow(freq="quarterly")
        ada = [(pd.Timestamp(k), _kas_operasi(q, k)) for k in sorted(q.columns)]
        ada = [x for x in ada if x[1] is not None][-4:]
        if len(ada) == 4 and 260 <= (ada[-1][0] - ada[0][0]).days <= 290:
            return [sum(v for _, v in ada), str(ada[-1][0].date())]
    except Exception as e:  # pelengkap saja, tidak boleh menggagalkan data utama
        print(f"{t.ticker}: kas operasi 12 bulan tidak terbaca ({type(e).__name__})")
    return None


def fundamental(simbol):
    """Ringkasan mentah laporan keuangan satu emiten, dalam mata uang laporannya."""
    t = yf.Ticker(simbol)
    info = t.get_info() or {}
    laba, neraca, kas = t.get_income_stmt(), t.get_balance_sheet(), t.get_cash_flow()
    laba_q, neraca_q = t.get_income_stmt(freq="quarterly"), t.get_balance_sheet(freq="quarterly")
    if laba is None or laba.empty or neraca is None or neraca.empty:
        raise ValueError("laporan keuangan kosong")

    tahunan = []
    for kol in sorted(laba.columns):
        if _angka(laba, NI, kol) is None:
            continue
        ada_n, ada_k = kol in neraca.columns, kas is not None and kol in kas.columns
        tahunan.append({
            "tgl": str(pd.Timestamp(kol).date()),
            "laba": _angka(laba, NI, kol),
            "pendapatan": _angka(laba, ["TotalRevenue"], kol),
            "ekuitas": _angka(neraca, EK, kol) if ada_n else None,
            "utang": _angka(neraca, ["TotalDebt"], kol) if ada_n else None,
            "aset": _angka(neraca, ["TotalAssets"], kol) if ada_n else None,
            "saham": _angka(neraca, ["OrdinarySharesNumber", "ShareIssued"], kol) if ada_n else None,
            "kas_operasi": _kas_operasi(kas, kol) if ada_k else None,
        })
    kuartal = []
    if laba_q is not None and not laba_q.empty:
        kuartal = [{"tgl": str(pd.Timestamp(k).date()), "laba": _angka(laba_q, NI, k)}
                   for k in sorted(laba_q.columns) if _angka(laba_q, NI, k) is not None]
    akhir = None
    for tabel in (neraca_q, neraca):
        if tabel is None or tabel.empty:
            continue
        for kol in sorted(tabel.columns, reverse=True):
            if _angka(tabel, EK, kol) is not None:
                akhir = {"tgl": str(pd.Timestamp(kol).date()),
                         "ekuitas": _angka(tabel, EK, kol),
                         "utang": _angka(tabel, ["TotalDebt"], kol),
                         "aset": _angka(tabel, ["TotalAssets"], kol)}
                break
        if akhir:
            break
    return {
        "nama": info.get("longName") or info.get("shortName") or simbol,
        "sektor": info.get("sector") or "", "industri": info.get("industry") or "",
        "mata_uang": info.get("financialCurrency") or None,
        "jumlah_saham": info.get("impliedSharesOutstanding") or info.get("sharesOutstanding"),
        "tahunan": tahunan, "kuartal": kuartal, "neraca_akhir": akhir,
        "kas_12_bulan": _kas_12_bulan(t), "versi": VERSI, "diambil": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
