"""Data grafik untuk web app: harian untuk setahun terakhir, mingguan untuk sebelumnya, supaya ringan di HP."""
import json
import math

import pandas as pd


def _ringkas(x):
    if x is None or x != x or math.isinf(x):
        return None
    return round(x, 4) if abs(x) < 10 else round(x, 2) if abs(x) < 100 else round(x, 1) if abs(x) < 10000 else round(x)


def susun(deret, tahun=5):
    """{nama: Series} -> {"t": [tanggal], "s": {nama: [nilai]}} pada sumbu tanggal yang sama."""
    d = pd.concat(deret, axis=1).sort_index()
    d = d[~d.index.duplicated(keep="last")].ffill(limit=10)
    akhir = d.index[-1]
    if tahun:
        d = d.loc[akhir - pd.DateOffset(years=tahun, days=7):]
    batas = akhir - pd.DateOffset(years=1, days=7)
    lama = d.loc[:batas]
    lama = lama.groupby(lama.index.to_period("W")).tail(1)
    d = pd.concat([lama, d.loc[d.index > batas]]).dropna(how="all")
    return {"t": [str(x.date()) for x in d.index], "s": {str(k): [_ringkas(v) for v in d[k].astype(float)] for k in d}}


def tulis(folder, nama, isi):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{nama}.json").write_text(json.dumps(isi, separators=(",", ":"), allow_nan=False), "utf-8")
