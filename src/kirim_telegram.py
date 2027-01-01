"""Menyusun dan mengirim pesan Telegram. Token hanya dibaca dari GitHub Secrets."""
import html
import os

import requests


def _panggil(metode, **isi):
    token = os.environ["TELEGRAM_TOKEN"].strip()
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/{metode}", json=isi, timeout=30)
        j = r.json()
    except (requests.RequestException, ValueError) as e:
        # Pesan galat asli memuat alamat berisi token, jadi tidak boleh ikut tercetak di log.
        raise RuntimeError(f"Telegram tidak bisa dihubungi ({type(e).__name__})") from None
    if not j.get("ok"):
        raise RuntimeError(f"Telegram menolak: {j.get('description')}")
    return j["result"]


def _catat(jenis, teks):
    """Tampil di halaman ringkasan Actions, jadi tidak perlu membuka log."""
    print(f"::{jenis} title=Telegram::{teks}")


def _balas_chat_id(bot):
    ids = {u["message"]["chat"]["id"] for u in _panggil("getUpdates") if "message" in u}
    for i in ids:
        _panggil("sendMessage", chat_id=i, text=f"Chat ID Anda: {i}\nSimpan angka ini di GitHub Secrets dengan nama TELEGRAM_CHAT_ID.")
    return (f"Chat ID yang benar sudah dikirim oleh bot @{bot}. Simpan sebagai TELEGRAM_CHAT_ID." if ids else
            f"Token ini milik bot @{bot}, dan belum ada pesan masuk ke bot itu. Kirim halo ke @{bot}, lalu jalankan lagi.")


def potong(teks, batas=4000):
    """Batas Telegram 4096 huruf. Dipotong per baris supaya tanda HTML tidak terputus."""
    while len(teks) > batas and "\n" in teks:
        teks = teks.rsplit("\n", 1)[0]
    return teks[:batas]


def kirim(teks):
    """True bila terkirim. Gangguan Telegram tidak pernah menggagalkan analisa."""
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    if not token:
        _catat("warning", "TELEGRAM_TOKEN belum diisi, pesan tidak dikirim.")
        return False
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    try:
        bot = _panggil("getMe")["username"]
        if not chat:
            _catat("warning", "TELEGRAM_CHAT_ID belum diisi. " + _balas_chat_id(bot))
            return False
        if not chat.removeprefix("-").isdigit():
            sebab = "isinya harus angka saja"
        elif chat == token.split(":")[0]:
            sebab = "yang diisi adalah nomor bot, bukan Chat ID Anda"
        else:
            try:
                _panggil("sendMessage", chat_id=chat, text=potong(teks), parse_mode="HTML",
                         link_preview_options={"is_disabled": True})
                print(f"Pesan terkirim lewat @{bot}.")
                return True
            except RuntimeError as e:
                sebab = str(e)
                if "chat" not in sebab.lower() and "blocked" not in sebab.lower():
                    raise
        _catat("error", f"TELEGRAM_CHAT_ID salah ({sebab}). " + _balas_chat_id(bot))
    except RuntimeError as e:
        _catat("error", f"{e}. " + ("Token salah, salin ulang dari BotFather." if "Unauthorized" in str(e) or "Not Found" in str(e) else ""))
    return False


def rp(x):
    return f"{x:,.0f}".replace(",", ".")


def rentang(m):
    return rp(m[0]) if m[0] == m[1] else f"{rp(m[0])}–{rp(m[1])}"


def pct(x, d=1):
    return f"{x * 100:+.{d}f}%".replace(".", ",")


EMAS = {"mendukung": "kondisi mendukung", "campuran": "kondisi campuran", "menekan": "kondisi belum mendukung"}


def label_risiko(m):
    return f" | {m['risiko']['tingkat'].capitalize()} risk" if m.get("risiko") else ""


def baris_emas(m):
    tekan = [f["nama"] for f in m["faktor"] if f["arah"] == -1]
    dukung = [f["nama"] for f in m["faktor"] if f["arah"] == 1]
    b = ["", f"<b>Emas</b>: {EMAS[m['kondisi']]}",
         f"Harga dunia Rp{rp(m['gram'])}/gram ({pct(m['ubah_1b'])} sebulan), US${rp(m['usd'])}/ons"]
    if dukung:
        b.append("Mendukung: " + html.escape(", ".join(dukung)))
    if tekan:
        b.append("Menekan: " + html.escape(", ".join(tekan)))
    r = m["riwayat"]["1 tahun"][m["kondisi"]]
    if r:
        b.append(f"<i>Dulu pada kondisi serupa, {r['balik_modal'] * 100:.0f}% pembelian {html.escape(m['produk']['produk'])} sudah balik modal setelah 1 tahun.</i>")
    return b


def baris_dana(r):
    b = ["", "<b>Reksa dana</b>, 3 teratas yang lolos"]
    for j, nama in (("pasar-uang", "Pasar uang"), ("pendapatan-tetap", "Pendapatan tetap"), ("saham", "Saham")):
        l = sorted((f for f in r["daftar"] if f["jenis"] == j and f["status"] == "lolos"), key=lambda f: -f["skor"])
        b.append(f"• {nama}: " + (html.escape(", ".join(f["nama"] for f in l[:3])) if l else "belum ada yang lolos"))
    return b


def baris_kripto(m):
    b = ["", "<b>Kripto</b>, semuanya High risk kecuali USDT"]
    for k in m["koin"]:
        if k["stabil"]:
            b.append(f"• {k['kode']}: Rp{rp(k['rp'])}")
        else:
            harga = rp(k["usd"]) if k["usd"] >= 100 else f"{k['usd']:.2f}".replace(".", ",")
            b.append(f"• {k['kode']}: US${harga} ({pct(k['r1h'])}), {EMAS[k['kondisi']]}")
    return b


def susun(h, pegangan, url, emas=None, dana=None, koin=None):
    e = html.escape
    b = [f"<b>Radar Saham</b>, data penutupan {h['tanggal_teks']}",
         f"IHSG {rp(h['pasar']['ihsg'])} ({pct(h['pasar']['ubah'])}), pasar {h['pasar']['kondisi']}", ""]
    if pegangan:
        b.append("<b>Saham yang Anda pegang</b>")
        for p in pegangan:
            if p["harga"] is None:
                b.append(f"• {e(p['kode'])}: data tidak tersedia, cek di Stockbit")
            else:
                b.append(f"• {e(p['kode'])} {rp(p['harga'])}: " +
                         ("⚠️ " + e("; ".join(p["peringatan"])) if p["peringatan"] else "tidak ada tanda pelemahan") +
                         (f" (hari ini ex-dividen Rp{rp(p['dividen'])}, harga wajar turun sebesar itu)" if p.get("dividen") else ""))
        b.append("")
    b.append("<b>Rencana harian, hari bursa berikutnya</b>")
    u = h["uji_harian"]
    if not h["harian"]:
        b.append("Tidak ada saham yang memenuhi syarat.")
    for r in h["harian"]:
        b.append(f"• <b>{r['kode']}</b> ({r['pola']})\n   Masuk {rentang(r['masuk'])} | Target {rp(r['target'])} | Cut loss {rp(r['cut_loss'])}{label_risiko(r)}")
    if u.get("transaksi"):
        b.append(f"<i>Uji historis: {u['transaksi']} transaksi, rata-rata {pct(u['rata_bersih'], 2)} per transaksi setelah biaya." +
                 (" Aturan ini belum terbukti untung, pakai untuk simulasi saja." if u["rata_bersih"] <= 0 else "") + "</i>")
    for judul, kunci in (("Jangka menengah (3–6 bulan)", "menengah"), ("Jangka panjang (1–3 tahun)", "panjang")):
        lolos = [s for s in h["saham"] if s.get(kunci) and s[kunci]["status"] == "lolos"]
        lolos.sort(key=lambda s: (s["panjang"]["taksiran_berjauhan"], -s["panjang"]["skor"]) if kunci == "panjang" else (False, -(s["menengah"]["yoy"] or 0)))
        b += ["", f"<b>{judul}</b>"]
        if not lolos:
            b.append("Tidak ada saham yang memenuhi semua syarat.")
        for s in lolos[:5]:
            m = s[kunci]
            b.append(f"• <b>{s['kode']}</b> {rp(s['harga'])} | " + (
                f"nilai wajar {rp(m['nilai_wajar'])} (taksiran {rp(min(m['rinci_nilai'].values()))}–{rp(max(m['rinci_nilai'].values()))})" +
                (" ⚠️ belum tentu murah" if m["taksiran_berjauhan"] else "") if kunci == "panjang" else
                f"masuk {rentang(m['masuk'])}, target {rp(m['target'])}, batas rugi {rp(m['cut_loss'])}") + label_risiko(m))
        if len(lolos) > 5:
            b.append(f"  dan {len(lolos) - 5} lainnya di web app")
    if emas:
        b += baris_emas(emas)
    if dana:
        b += baris_dana(dana)
    if koin:
        b += baris_kripto(koin)
    if url:
        b += ["", f'<a href="{e(url)}">Buka web app</a>']
    b.append("\n<i>Hasil saringan aturan, bukan jaminan untung.</i>")
    return "\n".join(b)
