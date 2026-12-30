# Radar Saham: panduan pemasangan

Setiap Senin–Jumat sekitar pukul 18.17 WIB, tool ini mengambil data penutupan bursa, memilih saham menurut aturan, memperbarui web app, dan mengirim ringkasan ke Telegram. Jadwal GitHub bisa telat beberapa menit sampai lebih dari satu jam.

Siapkan akun GitHub (gratis) dan Telegram. Kerjakan dari laptop.

## 1. Simpan program di GitHub
1. Buka https://github.com/new, isi nama `radar-saham`, pilih **Public**, lalu **Create repository**. Pada paket gratis, web app hanya bisa terbit dari repository Public.
2. Ekstrak file zip di laptop dan buka foldernya.
3. Di halaman repository, klik **uploading an existing file**.
4. Pilih **semua isi** folder (termasuk folder `.github`), lalu seret ke halaman itu. Jangan menyeret folder luarnya. Di Mac, tekan Cmd+Shift+titik agar `.github` terlihat.
5. Klik **Commit changes**. Pastikan folder `.github` muncul di daftar.

## 2. Aktifkan web app
Buka **Settings → Pages**. Pada **Source**, pilih **GitHub Actions**.

## 3. Buat bot Telegram
1. Di Telegram, cari **@BotFather** (centang biru), kirim `/newbot`, lalu ikuti petunjuknya.
2. BotFather memberi token. Token ini seperti kata sandi: jangan dibagikan atau ditempel di chat mana pun.
3. Di GitHub, buka **Settings → Secrets and variables → Actions → New repository secret**. Isi Name `TELEGRAM_TOKEN`, Secret dengan token tadi, lalu simpan.
4. Buka bot Anda di Telegram dan kirim pesan apa saja, misalnya `halo`.

## 4. Jalankan pertama kali
1. Buka tab **Actions → Analisa saham → Run workflow**. Tunggu beberapa menit sampai tanda centang hijau.
2. Bot membalas dengan **Chat ID Anda**. Simpan angkanya sebagai secret baru bernama `TELEGRAM_CHAT_ID`.
3. Klik **Run workflow** sekali lagi. Ringkasan masuk ke Telegram.
4. Alamat web app: `https://NAMA-AKUN.github.io/radar-saham/`. Di HP, buka menu browser lalu pilih **Tambahkan ke layar utama**.

## 5. Peringatan untuk saham yang dipegang (opsional)
Buat secret bernama `PEGANGAN` berisi kode saham dipisah koma, misalnya `BBCA, TLKM`. Kondisinya dikirim ke Telegram saja, tidak tampil di web app. Perbarui isinya setiap kali Anda membeli atau menjual.

## Yang perlu diketahui
- **Siapa pun yang tahu alamatnya bisa membuka web app.** Isinya hanya hasil saringan. Token, Chat ID, dan daftar pegangan tersimpan sebagai secret.
- **Peringatan jual keluar malam hari**, bukan saat harga bergerak. Untuk cut loss pada jam bursa, pantau langsung di Stockbit.
- **Sumber data adalah Yahoo Finance**, gratis tetapi tidak resmi. Datanya bisa kosong, telat, atau salah. Pakai untuk pribadi, jangan disebarkan, dan cek lagi di Stockbit.
- **NPL dan CAR bank tidak tersedia.** Cek sendiri sebelum membeli saham bank.
- **Aksi korporasi dan berita tidak dibaca**, termasuk dividen, rights issue, dan suspensi.

## Mengubah aturan
Buka `config.json` di GitHub, klik ikon pensil, ubah, lalu commit.

| Bagian | Arti |
|---|---|
| `saham` | Daftar yang disaring. Bawaan: LQ45 per 18 Nov 2026, berlaku sampai 29 Jan 2027. Perbarui setelah itu. |
| `diskon_min` | 0.25 = harga minimal 25% di bawah nilai wajar |
| `roe_min`, `der_maks` | Syarat kesehatan keuangan |
| `biaya_modal` | 0.13 = imbal hasil 13% per tahun yang diminta. Makin tinggi, nilai wajar makin rendah. |
| `lonjakan_volume_min`, `sl_atr`, `tp_atr` | Aturan harian |
| `biaya_beli`, `biaya_jual` | Samakan dengan biaya di Stockbit |

Jangan mengubah aturan harian berulang kali sampai uji historisnya bagus. Aturan seperti itu biasanya hanya cocok dengan masa lalu.

## Bila ada masalah
| Gejala | Yang dicek |
|---|---|
| Tidak ada "Analisa saham" di Actions | Folder `.github` belum terunggah, atau folder luar ikut terunggah |
| Gagal di langkah Pages | Source di Settings → Pages belum GitHub Actions |
| "Hanya X dari 45 saham" atau "Tidak ada harga" | Yahoo sedang membatasi akses. Coba lagi 1–2 jam kemudian. |
| Bot tidak membalas Chat ID | Kirim pesan ke bot dulu, lalu Run workflow lagi |
| "Telegram menolak: Unauthorized" | Token salah salin |
