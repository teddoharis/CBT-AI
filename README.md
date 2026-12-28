# CBT-AI

CBT-AI adalah aplikasi ujian berbasis komputer untuk mengelola soal, jadwal dan token ujian, pembayaran mahasiswa, koreksi esai, serta rekap nilai. Aplikasi menyediakan antarmuka web dan versi konsol Python.

## Persyaratan

- Python 3
- Tidak memerlukan paket Python eksternal; aplikasi web dan konsol menggunakan pustaka standar Python.

## Menjalankan aplikasi web

Buka terminal di folder proyek, lalu jalankan:

```powershell
python web_server.py
```

Buka <http://127.0.0.1:8000/> di browser. Hentikan server dengan `Ctrl+C`.

Server web berjalan secara lokal dan menyimpan data ke berkas CSV di folder proyek. Untuk penggunaan nyata, jalankan di lingkungan yang sesuai, lindungi akses jaringan, dan jangan mempublikasikan berkas data.

## Deployment Vercel dan Supabase

Aplikasi dapat dijalankan sebagai fungsi serverless Python melalui `api/index.py` dan `vercel.json`.

Untuk menyimpan data secara terpusat, buat tabel Supabase dengan:

```text
supabase_schema.sql
```

Jalankan isi berkas tersebut di Supabase Dashboard melalui SQL Editor, lalu atur variabel lingkungan pada Vercel:

| Variabel | Keterangan |
| --- | --- |
| `SUPABASE_URL` | URL proyek Supabase |
| `SUPABASE_SERVICE_ROLE_KEY` | Kunci backend yang direkomendasikan |
| `SUPABASE_KEY` | Alternatif untuk kunci API |
| `SUPABASE_ANON_KEY` | Alternatif kunci API untuk kompatibilitas |
| `SUPABASE_TABLE` | Nama tabel penyimpanan (default: `cbt_tables`) |

Backend menyimpan setiap tabel CSV sebagai satu baris JSONB pada `cbt_tables`. Tabel tersebut dilindungi RLS; akses browser langsung tidak perlu dan tidak disarankan. `SUPABASE_SERVICE_ROLE_KEY` hanya boleh disimpan sebagai environment variable rahasia pada backend.

Jika variabel Supabase tidak dikonfigurasi, aplikasi tetap memakai berkas CSV lokal. Pada deployment Vercel, berkas CSV awal disalin ke direktori `/tmp/cbt_data` dan dapat digunakan sebagai data awal; gunakan Supabase untuk penyimpanan yang lebih permanen.

## Menjalankan aplikasi konsol

Untuk membuka antarmuka berbasis terminal:

```powershell
python cbt_ai.py
```

Pilih peran Dosen, Mahasiswa, atau Admin dari menu utama. Data yang digunakan berada di berkas CSV yang sama dengan aplikasi web.

## Fitur

### Dosen

- Menambah, mengubah, menghapus, mencari, dan mengimpor soal contoh.
- Membuat ujian dengan token, durasi, dan jadwal mulai/selesai.
- Mengatur apakah mahasiswa boleh meninjau hasil ujian.
- Mengaktifkan atau menonaktifkan ujian, menilai esai, dan melihat atau mengekspor rekap.

### Mahasiswa

- Masuk ke dashboard menggunakan NIM dan PIN.
- Melihat tagihan dan instruksi transfer, lalu mengirim nomor referensi transaksi (teks, tanpa unggah berkas) untuk diverifikasi.
- Memantau status pengajuan pembayaran dan mengirim ulang setelah penolakan disertai alasan.
- Mengikuti ujian dengan token jika pembayaran telah lunas dan ujian tersedia.
- Membaca dan menyetujui peraturan sebelum sesi dimulai; untuk sesi baru waktu berjalan setelah tombol mulai ditekan, sedangkan sesi yang dilanjutkan tetap berjalan.
- Melihat riwayat ujian; nilai akhir ditampilkan setelah semua esai selesai dikoreksi.
- Mengatur PIN akun.

### Admin

- Menambah tagihan mahasiswa dengan NIM 10 digit, nominal positif, dan instruksi pembayaran.
- Mengubah tagihan berstatus BELUM atau DITOLAK; membatalkan hanya tagihan BELUM yang belum memiliki pengajuan.
- Memeriksa pengajuan referensi transaksi yang menunggu, lalu menyetujui atau menolak dengan alasan.
- Mengelola akun Dosen serta memantau dan mengekspor rekap nilai.
- Mengubah PIN Admin melalui panel administrasi.

## Aturan dan validasi

- Token ujian baru harus terdiri dari 6–10 huruf atau angka.
- Bobot soal harus bilangan bulat dari 1 sampai 100.
- NIM untuk tagihan baru harus tepat 10 angka. Data mahasiswa lama tetap tersimpan dan dapat digunakan.
- Nominal tagihan harus bilangan bulat lebih besar dari 0. Pengajuan menyimpan waktu pengiriman dan waktu keputusan Admin; alasan penolakan wajib diisi.
- Pindah tab/jendela atau keluar dari layar penuh saat ujian dihitung sebagai pelanggaran. Setelah 3 pelanggaran, jawaban dikirim otomatis.
- Soal dan urutan pilihan ganda diacak untuk sesi ujian. Jawaban tetap dinilai berdasarkan kunci aslinya.
- Hasil esai berstatus menunggu koreksi sampai dosen menyelesaikan penilaian.

## Berkas proyek

```text
cbt_ai.py             Logika aplikasi konsol dan pengelolaan data CSV
web_server.py         Server HTTP dan API untuk antarmuka web
supabase_store.py     Penyimpanan data melalui Supabase REST API
supabase_schema.sql   Skema tabel penyimpanan JSONB untuk Supabase
vercel.json           Routing deployment Vercel
web/
  body.html           Struktur halaman dan formulir
  data.js             Interaksi, autentikasi UI, dan tampilan data
  style.css           Gaya antarmuka
api/
  index.py            Adapter untuk deployment fungsi serverless Python
tests/
  test_f1_f3_web.py   Tes regresi API
  test_payment_flow.py Tes alur pembayaran konsol
```

## Data

Data aplikasi disimpan dalam CSV di folder proyek:

| Berkas | Isi |
| --- | --- |
| `akun_dosen.csv` | Akun Dosen |
| `bank_soal.csv` | Bank soal |
| `ujian.csv` | Token, jadwal, durasi, dan pengaturan ujian |
| `pembayaran.csv` | Tagihan, instruksi pembayaran, referensi transaksi, dan status verifikasi mahasiswa |
| `jawaban_esai.csv` | Jawaban esai beserta skor dan catatan koreksi |
| `rekap_nilai.csv` | Rekap hasil ujian |

Struktur kolom `jawaban_esai.csv` adalah `token,nim,id_soal,jawaban,bobot,skor,catatan`. Kolom `bobot` menyimpan bobot soal saat ujian dikumpulkan, sehingga perubahan bobot bank soal tidak mengubah batas koreksi lama. Kolom `skor` diisi dosen setelah koreksi; kolom `catatan` berisi masukan koreksi. Baris lama tanpa kolom `bobot` tetap didukung dengan bobot bank soal sebagai fallback.

Dashboard Dosen menyediakan tombol **Upload CSV** pada bagian Bank Soal. Format header yang didukung:

```text
PG:  jenis,pertanyaan,opsi_a,opsi_b,opsi_c,opsi_d,kunci,bobot
ESAI: jenis,pertanyaan,kunci,bobot
```

Alias header juga dapat dipakai, misalnya `question`, `weight`, `pilihan_a`, atau `rubrik`. Untuk soal PG, semua opsi dan kunci A–D wajib diisi. Nilai bobot harus 1–100. Pertanyaan yang sama milik dosen tersebut tidak diimpor ulang.

Berkas tambahan seperti `pin_mahasiswa.csv`, `pin_admin.csv`, dan `sesi_ujian.csv` dapat dibuat untuk menyimpan hash PIN atau sesi ujian. Jangan menghapus atau mengedit berkas data saat aplikasi sedang digunakan. Buat salinan cadangan sebelum melakukan perubahan manual.

## Akun awal dan keamanan

Pada instalasi baru, ID Admin adalah `ADMIN` dan PIN awalnya `1234`. Segera ganti PIN tersebut melalui dashboard Admin. PIN awal mahasiswa adalah NIM yang dibalik; mahasiswa disarankan menggantinya setelah masuk. Akun Dosen awal, bila tersedia, tercatat dalam `akun_dosen.csv`.

Jangan gunakan PIN awal atau data contoh pada deployment yang dapat diakses publik. File CSV dapat berisi data pribadi dan nilai mahasiswa; batasi akses folder proyek dan buat cadangan dengan aman.

## Menjalankan tes

Dari folder proyek:

```powershell
python -m unittest discover -s tests
```

Tes menggunakan direktori sementara untuk data uji, bukan berkas CSV utama proyek.
