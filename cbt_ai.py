import csv
import hashlib
import hmac
import io
import os
import re
import secrets
import shutil
from datetime import datetime

import supabase_store

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
if os.environ.get("VERCEL"):
    BASE_DIR = os.path.join("/tmp", "cbt_data")
    os.makedirs(BASE_DIR, exist_ok=True)
    for _csv_name in (
        "akun_dosen.csv",
        "bank_soal.csv",
        "ujian.csv",
        "pembayaran.csv",
        "pin_admin.csv",
        "pin_mahasiswa.csv",
        "sesi_ujian.csv",
        "jawaban_esai.csv",
        "rekap_nilai.csv",
    ):
        _src = os.path.join(REPO_DIR, _csv_name)
        _dst = os.path.join(BASE_DIR, _csv_name)
        if os.path.exists(_src) and not os.path.exists(_dst):
            shutil.copy2(_src, _dst)
else:
    BASE_DIR = REPO_DIR

FIELD_AKUN_DOSEN = ["id_dosen", "nama", "pin"]
FIELD_BANK_SOAL = [
    "id_soal", "id_dosen", "jenis", "pertanyaan",
    "opsi_a", "opsi_b", "opsi_c", "opsi_d", "kunci", "bobot",
]
FIELD_UJIAN = [
    "token", "id_dosen", "nama_ujian", "status",
    "durasi_menit", "waktu_mulai", "waktu_selesai", "boleh_review",
]
FIELD_PEMBAYARAN = [
    "nim", "nama", "nominal", "instruksi_pembayaran", "kode_bukti",
    "status", "waktu_pengajuan", "waktu_konfirmasi", "alasan_tolak",
]
FIELD_PIN_MAHASISWA = ["nim", "salt", "hash_pin"]
FIELD_PIN_ADMIN = ["id_admin", "salt", "hash_pin"]
FIELD_SESI_UJIAN = [
    "token", "nim", "waktu_mulai", "batas_waktu",
    "jawaban_json", "ragu_json", "pelanggaran", "status",
]
FIELD_JAWABAN_ESAI = ["token", "nim", "id_soal", "jawaban", "bobot", "skor", "catatan"]
FIELD_REKAP_NILAI = [
    "token", "nim", "nama", "poin_pg", "poin_esai",
    "total_bobot", "nilai_akhir", "predikat", "status_nilai", "waktu_selesai",
]
TOKEN_CADANGAN = ("CBT2026A", "CBT2026B")

SOAL_CONTOH = [
    {
        "pertanyaan": "Fungsi untuk menampilkan output ke layar adalah ...",
        "opsi": {"A": "input()", "B": "len()", "C": "print()", "D": "type()"},
        "kunci": "C",
    },
    {
        "pertanyaan": "Simbol untuk komentar satu baris di Python adalah ...",
        "opsi": {"A": "//", "B": "#", "C": "/*", "D": "--"},
        "kunci": "B",
    },
    {
        "pertanyaan": "Tipe data untuk bilangan bulat di Python adalah ...",
        "opsi": {"A": "float", "B": "int", "C": "str", "D": "bool"},
        "kunci": "B",
    },
    {
        "pertanyaan": "Siapa Presiden selanjutnya",
        "opsi": {"A": "teddo", "B": "rafa", "C": "abdi", "D": "alfa"},
        "kunci": "A",
    },
]


def _resolve_path(nama_berkas, untuk_tulis=False):
    """Menentukan path berkas relatif terhadap folder proyek jika bukan path absolut."""
    if os.path.isabs(nama_berkas):
        return nama_berkas
    return os.path.join(BASE_DIR, nama_berkas)


def _input_int(prompt, minimal=None, maksimal=None):
    """Meminta input bilangan bulat dengan validasi rentang."""
    while True:
        teks = input(prompt).strip()
        try:
            nilai = int(teks)
        except ValueError:
            print("Input harus berupa angka.")
            continue
        if minimal is not None and nilai < minimal:
            print(f"Nilai minimal adalah {minimal}.")
            continue
        if maksimal is not None and nilai > maksimal:
            print(f"Nilai maksimal adalah {maksimal}.")
            continue
        return nilai


def _tulis_csv(nama_berkas, fieldnames, rows):
    """Menyimpan daftar dictionary ke Supabase (jika dikonfigurasi) atau file CSV."""
    table_name = supabase_store.table_key_for(nama_berkas)
    if table_name and supabase_store.is_configured():
        supabase_store.write_rows(table_name, fieldnames, rows)
        return
    path = _resolve_path(nama_berkas, untuk_tulis=True)
    parent = os.path.dirname(path)
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as berkas:
            penulis = csv.DictWriter(berkas, fieldnames=fieldnames)
            penulis.writeheader()
            penulis.writerows(rows)
    except (OSError, csv.Error) as exc:
        raise RuntimeError(f"Gagal menyimpan {nama_berkas}: {exc}") from exc


def _baca_csv_lokal(nama_berkas, pesan_kosong=None):
    """Membaca file CSV lokal menjadi list of dict dengan nilai teks sudah di-strip."""
    path = _resolve_path(nama_berkas)
    hasil = []
    try:
        with open(path, "r", newline="", encoding="utf-8") as berkas:
            for baris in csv.DictReader(berkas):
                hasil.append({k: (v.strip() if v is not None else "") for k, v in baris.items()})
    except FileNotFoundError:
        if pesan_kosong:
            print(pesan_kosong)
        return []
    except OSError as exc:
        raise RuntimeError(f"Gagal membaca {nama_berkas}: {exc}") from exc
    return hasil


def _baca_csv(nama_berkas, pesan_kosong=None):
    """Membaca data dari Supabase (jika dikonfigurasi) atau file CSV lokal.

    Jika tabel belum ada di Supabase namun file CSV lokal tersedia,
    data awal akan otomatis disalin (seed) ke Supabase pada pembacaan pertama.
    """
    table_name = supabase_store.table_key_for(nama_berkas)
    if table_name and supabase_store.is_configured():
        rows = supabase_store.read_rows(table_name)
        if rows is not None:
            return rows
        seed_rows = _baca_csv_lokal(nama_berkas, pesan_kosong)
        if seed_rows:
            fieldnames = list(seed_rows[0].keys())
            supabase_store.write_rows(table_name, fieldnames, seed_rows)
        return seed_rows
    return _baca_csv_lokal(nama_berkas, pesan_kosong)


# ===== MODUL AKUN DOSEN (F1) =====
def muat_akun_dosen(nama_berkas="akun_dosen.csv"):
    """Memuat akun dosen menjadi dictionary dengan kunci id_dosen."""
    daftar_dosen = {}
    baris_list = _baca_csv(nama_berkas, "Berkas akun dosen belum ada.")
    for baris in baris_list:
        id_dosen = baris["id_dosen"].upper()
        baris["id_dosen"] = id_dosen
        daftar_dosen[id_dosen] = baris
    return daftar_dosen


def simpan_akun_dosen(daftar_dosen, nama_berkas="akun_dosen.csv"):
    """Menyimpan seluruh akun dosen ke berkas CSV."""
    rows = [
        {
            "id_dosen": d["id_dosen"],
            "nama": d["nama"],
            "pin": d["pin"],
        }
        for d in daftar_dosen.values()
    ]
    _tulis_csv(nama_berkas, FIELD_AKUN_DOSEN, rows)


def buat_hash_pin(pin):
    """Membuat hash PBKDF2-SHA256 beserta salt acak untuk PIN."""
    salt = secrets.token_bytes(16)
    hash_pin = hashlib.pbkdf2_hmac("sha256", str(pin).encode("utf-8"), salt, 200_000)
    return {"salt": salt.hex(), "hash_pin": hash_pin.hex()}


def verifikasi_pin(pin, data_hash):
    """Memverifikasi PIN terhadap pasangan salt dan hash_pin."""
    try:
        salt = bytes.fromhex(data_hash["salt"])
        hash_tersimpan = bytes.fromhex(data_hash["hash_pin"])
    except (KeyError, TypeError, ValueError):
        return False
    hash_input = hashlib.pbkdf2_hmac("sha256", str(pin).encode("utf-8"), salt, 200_000)
    return hmac.compare_digest(hash_input, hash_tersimpan)


def buat_hash_pin_dosen(pin):
    """Mengemas hash PBKDF2-SHA256 menjadi string tunggal untuk kolom PIN dosen."""
    h = buat_hash_pin(pin)
    return f"pbkdf2${h['salt']}${h['hash_pin']}"


def verifikasi_pin_dosen(pin, nilai_tersimpan):
    """Memverifikasi PIN dosen (mendukung format hash pbkdf2$... maupun plaintext lama)."""
    teks = str(nilai_tersimpan or "")
    if teks.startswith("pbkdf2$"):
        bagian = teks.split("$")
        if len(bagian) != 3:
            return False
        return verifikasi_pin(pin, {"salt": bagian[1], "hash_pin": bagian[2]})
    return hmac.compare_digest(str(pin), teks)


def login_dosen(daftar_dosen, maksimal_percobaan=3):
    """Login dosen dengan ID dan PIN. Mengembalikan id_dosen bila berhasil, None bila gagal."""
    percobaan = 0
    while percobaan < maksimal_percobaan:
        id_dosen = input("ID dosen: ").strip().upper()
        pin = input("PIN: ").strip()
        if id_dosen in daftar_dosen and verifikasi_pin_dosen(pin, daftar_dosen[id_dosen]["pin"]):
            print(f"Selamat datang, {daftar_dosen[id_dosen]['nama']}.")
            return id_dosen
        percobaan += 1
        print(f"ID atau PIN salah. Sisa percobaan: {maksimal_percobaan - percobaan}")
    return None


# ===== MODUL BANK SOAL (F2) =====
def muat_bank_soal(nama_file="bank_soal.csv"):
    """Memuat bank soal dari file CSV menjadi list of dictionary."""
    bank_soal = []
    baris_list = _baca_csv(nama_file, "Berkas bank soal belum ada.")
    for baris in baris_list:
        try:
            jenis = baris.get("jenis", "PG").upper() or "PG"
            if jenis == "PG":
                opsi = {
                    "A": baris.get("opsi_a", ""),
                    "B": baris.get("opsi_b", ""),
                    "C": baris.get("opsi_c", ""),
                    "D": baris.get("opsi_d", ""),
                }
            else:
                opsi = {}
            soal = {
                "id_soal": int(baris["id_soal"]),
                "id_dosen": baris.get("id_dosen", "").upper(),
                "jenis": jenis,
                "pertanyaan": baris["pertanyaan"],
                "opsi": opsi,
                "kunci": baris.get("kunci", "").upper() if jenis == "PG" else baris.get("kunci", ""),
                "bobot": int(baris.get("bobot") or 10),
            }
            bank_soal.append(soal)
        except (ValueError, KeyError) as e:
            print(f"Baris soal dilewati karena format tidak valid: {e}")
    return bank_soal


def simpan_bank_soal(bank_soal, nama_file="bank_soal.csv"):
    """Menyimpan bank soal ke file CSV."""
    rows = []
    for soal in bank_soal:
        opsi = soal.get("opsi", {})
        rows.append({
            "id_soal": soal["id_soal"],
            "id_dosen": soal["id_dosen"],
            "jenis": soal["jenis"],
            "pertanyaan": soal["pertanyaan"],
            "opsi_a": opsi.get("A", ""),
            "opsi_b": opsi.get("B", ""),
            "opsi_c": opsi.get("C", ""),
            "opsi_d": opsi.get("D", ""),
            "kunci": soal["kunci"],
            "bobot": soal["bobot"],
        })
    _tulis_csv(nama_file, FIELD_BANK_SOAL, rows)


def soal_milik_dosen(bank_soal, id_dosen):
    """Mengembalikan hanya soal yang dibuat oleh dosen tertentu."""
    target = id_dosen.strip().upper()
    return [soal for soal in bank_soal if soal["id_dosen"].upper() == target]


def buat_id_soal_baru(bank_soal, daftar_esai=None):
    """Membuat ID soal baru yang belum dipakai bank maupun jawaban esai lama."""
    ids = [soal["id_soal"] for soal in bank_soal]
    if daftar_esai is None:
        daftar_esai = muat_jawaban_esai()
    ids.extend(e["id_soal"] for e in daftar_esai)
    return max(ids, default=0) + 1


def tambah_soal(bank_soal, id_dosen="D01"):
    """Menambahkan soal baru (PG atau ESAI) ke bank soal."""
    print("\n=== Tambah Soal Baru ===")
    jenis = input("Jenis soal (PG/ESAI) [PG]: ").strip().upper() or "PG"
    while jenis not in ["PG", "ESAI"]:
        print("Jenis soal harus PG atau ESAI.")
        jenis = input("Jenis soal (PG/ESAI): ").strip().upper()

    pertanyaan = ""
    while not pertanyaan:
        pertanyaan = input("Pertanyaan: ").strip()
        if not pertanyaan:
            print("Pertanyaan tidak boleh kosong.")

    if jenis == "PG":
        opsi = {}
        for huruf in ["A", "B", "C", "D"]:
            teks_opsi = ""
            while not teks_opsi:
                teks_opsi = input(f"Opsi {huruf}: ").strip()
                if not teks_opsi:
                    print(f"Opsi {huruf} tidak boleh kosong.")
            opsi[huruf] = teks_opsi
        kunci = input("Kunci jawaban (A/B/C/D): ").strip().upper()
        while kunci not in ["A", "B", "C", "D"]:
            print("Kunci jawaban harus A, B, C, atau D.")
            kunci = input("Kunci jawaban (A/B/C/D): ").strip().upper()
        bobot_default = 10
    else:
        opsi = {}
        kunci = input("Kata kunci / rubrik jawaban esai (opsional): ").strip()
        bobot_default = 20

    bobot_input = input(f"Bobot nilai [{bobot_default}]: ").strip()
    if bobot_input:
        try:
            bobot = max(1, int(bobot_input))
        except ValueError:
            print(f"Bobot tidak valid, menggunakan nilai bawaan {bobot_default}.")
            bobot = bobot_default
    else:
        bobot = bobot_default

    id_baru = buat_id_soal_baru(bank_soal)
    bank_soal.append({
        "id_soal": id_baru,
        "id_dosen": id_dosen.upper(),
        "jenis": jenis,
        "pertanyaan": pertanyaan,
        "opsi": opsi,
        "kunci": kunci,
        "bobot": bobot,
    })
    print(f"Soal {jenis} berhasil ditambahkan dengan ID {id_baru}.")
    return bank_soal


def tampilkan_semua_soal(bank_soal):
    """Menampilkan daftar soal beserta rincian jenis, bobot, dan kuncinya."""
    if not bank_soal:
        print("Bank soal masih kosong.")
        return
    print("\n=== Daftar Bank Soal ===")
    for soal in bank_soal:
        kunci_info = soal["kunci"] if soal["kunci"] else "-"
        print(
            f"[{soal['id_soal']}] ({soal['jenis']} | Bobot: {soal['bobot']} | "
            f"Dosen: {soal['id_dosen']}) {soal['pertanyaan']} (Kunci: {kunci_info})"
        )
        if soal["jenis"] == "PG":
            for huruf in ["A", "B", "C", "D"]:
                print(f"    {huruf}. {soal['opsi'].get(huruf, '')}")


def ubah_soal(bank_soal, id_soal_dicari, id_dosen=None):
    """Mengubah data soal berdasarkan ID (dan opsional kepemilikan dosen)."""
    for soal in bank_soal:
        if soal["id_soal"] == id_soal_dicari:
            if id_dosen and soal["id_dosen"].upper() != id_dosen.upper():
                print("Anda tidak memiliki akses untuk mengubah soal milik dosen lain.")
                return bank_soal

            print(f"Mengubah soal [{soal['id_soal']}] ({soal['jenis']}): {soal['pertanyaan']}")
            pertanyaan_baru = input(f"Pertanyaan baru [{soal['pertanyaan']}]: ").strip()
            if pertanyaan_baru:
                soal["pertanyaan"] = pertanyaan_baru

            if soal["jenis"] == "PG":
                for huruf in ["A", "B", "C", "D"]:
                    nilai_lama = soal["opsi"].get(huruf, "")
                    opsi_baru = input(f"Opsi {huruf} baru [{nilai_lama}]: ").strip()
                    if opsi_baru:
                        soal["opsi"][huruf] = opsi_baru
                kunci_baru = input(f"Kunci jawaban baru [{soal['kunci']}]: ").strip().upper()
                if kunci_baru in ["A", "B", "C", "D"]:
                    soal["kunci"] = kunci_baru
            else:
                kunci_baru = input(f"Rubrik/kunci baru [{soal['kunci']}]: ").strip()
                if kunci_baru:
                    soal["kunci"] = kunci_baru

            bobot_baru = input(f"Bobot baru [{soal['bobot']}]: ").strip()
            if bobot_baru:
                try:
                    nilai_bobot = int(bobot_baru)
                    if nilai_bobot > 0:
                        soal["bobot"] = nilai_bobot
                except ValueError:
                    print("Bobot tidak valid, bobot lama dipertahankan.")

            print("Soal berhasil diperbarui.")
            return bank_soal

    print(f"Soal dengan ID {id_soal_dicari} tidak ditemukan.")
    return bank_soal


def hapus_soal(bank_soal, id_soal_dicari, id_dosen=None):
    """Menghapus soal dari bank soal dengan konfirmasi."""
    if not bank_soal:
        print("Bank soal masih kosong, tidak ada soal yang bisa dihapus.")
        return bank_soal

    for i, soal in enumerate(bank_soal):
        if soal["id_soal"] == id_soal_dicari:
            if id_dosen and soal["id_dosen"].upper() != id_dosen.upper():
                print("Anda tidak memiliki akses untuk menghapus soal milik dosen lain.")
                return bank_soal
            konfirmasi = input(
                f"Yakin ingin menghapus soal '{soal['pertanyaan']}'? (y/n): "
            ).strip().lower()
            if konfirmasi == "y":
                bank_soal.pop(i)
                print("Soal berhasil dihapus.")
            else:
                print("Penghapusan dibatalkan.")
            return bank_soal

    print(f"Soal dengan ID {id_soal_dicari} tidak ditemukan.")
    return bank_soal


def cari_soal(bank_soal, kata_kunci):
    """Mencari soal berdasarkan kata kunci pada teks pertanyaan (case-insensitive)."""
    kata_kunci_bersih = kata_kunci.strip().lower()
    hasil = [s for s in bank_soal if kata_kunci_bersih in s["pertanyaan"].lower()]
    print(f"\n=== Hasil Pencarian: '{kata_kunci}' ===")
    if not hasil:
        print("Tidak ada soal yang cocok.")
        return
    tampilkan_semua_soal(hasil)


def impor_soal_contoh(bank_soal, id_dosen):
    """Menambahkan soal contoh terintegrasi ke bank soal."""
    pertanyaan_ada = {
        soal["pertanyaan"].lower()
        for soal in soal_milik_dosen(bank_soal, id_dosen)
    }
    jumlah_impor = 0
    for contoh in SOAL_CONTOH:
        teks = contoh["pertanyaan"]
        if teks.lower() in pertanyaan_ada:
            continue
        bank_soal.append({
            "id_soal": buat_id_soal_baru(bank_soal),
            "id_dosen": id_dosen.upper(),
            "jenis": "PG",
            "pertanyaan": teks,
            "opsi": dict(contoh["opsi"]),
            "kunci": contoh["kunci"],
            "bobot": 10,
        })
        pertanyaan_ada.add(teks.lower())
        jumlah_impor += 1
    return jumlah_impor


def impor_soal_csv(bank_soal, id_dosen, teks_csv):
    """Mengimpor soal dari teks CSV dan mengembalikan jumlah serta daftar baris dilewati."""
    teks_csv = str(teks_csv or "").lstrip("\ufeff").strip()
    if not teks_csv:
        raise ValueError("File CSV kosong.")

    try:
        sample = teks_csv[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;")
            reader = csv.DictReader(io.StringIO(teks_csv), dialect=dialect)
        except csv.Error:
            first_line = teks_csv.splitlines()[0]
            delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
            reader = csv.DictReader(io.StringIO(teks_csv), delimiter=delimiter)
    except csv.Error:
        raise ValueError("Format CSV tidak dapat dibaca.")

    if not reader.fieldnames:
        raise ValueError("Header CSV tidak ditemukan.")

    normal = {
        str(nama).strip().lower(): nama
        for nama in reader.fieldnames
        if nama is not None
    }

    def ambil(baris, *nama):
        for key in nama:
            nama_asli = normal.get(key)
            if nama_asli is not None:
                nilai = baris.get(nama_asli)
                if nilai is not None:
                    return str(nilai).strip()
        return ""

    pertanyaan_ada = {
        soal["pertanyaan"].strip().lower()
        for soal in soal_milik_dosen(bank_soal, id_dosen)
    }
    jumlah = 0
    dilewati = []

    for nomor, baris in enumerate(reader, start=2):
        pertanyaan = ambil(baris, "pertanyaan", "question", "soal")
        jenis = ambil(baris, "jenis", "type").upper() or "PG"
        if not pertanyaan:
            dilewati.append({"baris": nomor, "alasan": "Pertanyaan kosong."})
            continue
        if jenis not in ("PG", "ESAI"):
            dilewati.append({"baris": nomor, "alasan": "Jenis harus PG atau ESAI."})
            continue
        if pertanyaan.lower() in pertanyaan_ada:
            dilewati.append({"baris": nomor, "alasan": "Pertanyaan sudah ada di bank soal."})
            continue

        try:
            bobot_teks = ambil(baris, "bobot", "weight")
            bobot = int(bobot_teks) if bobot_teks else (10 if jenis == "PG" else 20)
            if bobot < 1 or bobot > 100:
                raise ValueError
        except (TypeError, ValueError):
            dilewati.append({"baris": nomor, "alasan": "Bobot harus bilangan bulat 1 sampai 100."})
            continue

        if jenis == "PG":
            opsi = {
                "A": ambil(baris, "opsi_a", "pilihan_a", "a"),
                "B": ambil(baris, "opsi_b", "pilihan_b", "b"),
                "C": ambil(baris, "opsi_c", "pilihan_c", "c"),
                "D": ambil(baris, "opsi_d", "pilihan_d", "d"),
            }
            kunci = ambil(baris, "kunci", "key", "jawaban").upper()
            if any(not opsi[huruf] for huruf in ("A", "B", "C", "D")):
                dilewati.append({"baris": nomor, "alasan": "Pilihan A sampai D wajib diisi untuk soal PG."})
                continue
            if kunci not in ("A", "B", "C", "D"):
                dilewati.append({"baris": nomor, "alasan": "Kunci PG harus A, B, C, atau D."})
                continue
        else:
            opsi = {}
            kunci = ambil(baris, "kunci", "key", "rubrik")

        bank_soal.append({
            "id_soal": buat_id_soal_baru(bank_soal),
            "id_dosen": id_dosen.upper(),
            "jenis": jenis,
            "pertanyaan": pertanyaan,
            "opsi": opsi,
            "kunci": kunci,
            "bobot": bobot,
        })
        pertanyaan_ada.add(pertanyaan.lower())
        jumlah += 1

    return {"imported": jumlah, "skipped": dilewati}


# ===== MODUL UJIAN & TOKEN =====
def _parse_bool_flag(nilai):
    """Mengubah teks boolean dari CSV menjadi nilai logika."""
    return str(nilai or "").strip().lower() in ("1", "true", "ya", "yes", "y")


def muat_ujian(nama_berkas="ujian.csv"):
    """Memuat daftar ujian menjadi dictionary dengan kunci token (huruf besar)."""
    daftar_ujian = {}
    for baris in _baca_csv(nama_berkas):
        token = baris.get("token", "").upper()
        if not token:
            continue
        try:
            durasi_menit = max(1, int(baris.get("durasi_menit") or 30))
        except ValueError:
            durasi_menit = 30
        daftar_ujian[token] = {
            "token": token,
            "id_dosen": baris.get("id_dosen", "").upper(),
            "nama_ujian": baris.get("nama_ujian", ""),
            "status": baris.get("status", "NONAKTIF").upper(),
            "durasi_menit": durasi_menit,
            "waktu_mulai": baris.get("waktu_mulai", ""),
            "waktu_selesai": baris.get("waktu_selesai", ""),
            "boleh_review": _parse_bool_flag(baris.get("boleh_review", "0")),
        }
    return daftar_ujian


def simpan_ujian(daftar_ujian, nama_berkas="ujian.csv"):
    """Menyimpan daftar ujian ke file CSV."""
    rows = [
        {
            "token": u["token"],
            "id_dosen": u["id_dosen"],
            "nama_ujian": u["nama_ujian"],
            "status": u["status"],
            "durasi_menit": max(1, int(u.get("durasi_menit") or 30)),
            "waktu_mulai": u.get("waktu_mulai", ""),
            "waktu_selesai": u.get("waktu_selesai", ""),
            "boleh_review": "1" if u.get("boleh_review") else "0",
        }
        for u in daftar_ujian.values()
    ]
    _tulis_csv(nama_berkas, FIELD_UJIAN, rows)


def cek_jadwal_ujian(ujian, sekarang=None):
    """Memeriksa apakah ujian aktif dan berada dalam rentang jadwal mulai-selesai."""
    if ujian.get("status") != "AKTIF":
        return False, "Ujian sedang NONAKTIF."
    now = sekarang or datetime.now()
    mulai_str = str(ujian.get("waktu_mulai") or "").strip()
    selesai_str = str(ujian.get("waktu_selesai") or "").strip()
    if mulai_str:
        try:
            mulai_dt = datetime.fromisoformat(mulai_str.replace(" ", "T"))
            if now < mulai_dt:
                return False, f"Ujian belum dibuka (mulai {mulai_str.replace('T', ' ')})."
        except ValueError:
            pass
    if selesai_str:
        try:
            selesai_dt = datetime.fromisoformat(selesai_str.replace(" ", "T"))
            if now > selesai_dt:
                return False, f"Waktu jadwal ujian sudah berakhir ({selesai_str.replace('T', ' ')})."
        except ValueError:
            pass
    return True, ""


def _muat_token_dari_txt(nama_berkas):
    """Membaca daftar token dari file teks satu token per baris."""
    path = _resolve_path(nama_berkas)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as berkas:
        return [baris.strip().upper() for baris in berkas if baris.strip()]


def muat_token_valid(nama_berkas=None):
    """Memuat token ujian aktif beserta token latihan bawaan."""
    if nama_berkas:
        tokens = _muat_token_dari_txt(nama_berkas)
        return tokens if tokens else list(TOKEN_CADANGAN)

    token_set = []
    for u in muat_ujian().values():
        if u["status"] == "AKTIF" and u["token"] not in token_set:
            token_set.append(u["token"])

    for tok in TOKEN_CADANGAN:
        if tok not in token_set:
            token_set.append(tok)

    return token_set


def validasi_token(token, daftar_token_valid):
    """Memvalidasi kecocokan token secara case-insensitive."""
    return token.strip().upper() in [t.upper() for t in daftar_token_valid]


def kelola_ujian_dosen(id_dosen, daftar_ujian):
    """Menu pengelolaan ujian dan token milik dosen."""
    while True:
        ujian_dosen = [u for u in daftar_ujian.values() if u["id_dosen"] == id_dosen.upper()]
        print("\n=== Kelola Ujian & Token ===")
        if ujian_dosen:
            for u in ujian_dosen:
                print(
                    f"- Token: {u['token']} | {u['nama_ujian']} | "
                    f"Durasi: {u.get('durasi_menit', 30)} menit | Status: {u['status']}"
                )
        else:
            print("Belum ada ujian yang terdaftar untuk Anda.")

        print("\n1. Buat Ujian Baru")
        print("2. Ubah Status Ujian (AKTIF/NONAKTIF)")
        print("3. Kembali")
        pilihan = input("Pilih menu: ").strip()

        if pilihan == "1":
            token = input("Masukkan kode token ujian (mis. DPUAS02): ").strip().upper()
            if not token:
                print("Token tidak boleh kosong.")
                continue
            if token in daftar_ujian:
                print("Token sudah digunakan. Gunakan kode lain.")
                continue
            nama_ujian = input("Nama ujian: ").strip()
            if not nama_ujian:
                print("Nama ujian tidak boleh kosong.")
                continue
            durasi_teks = input("Durasi ujian dalam menit [30]: ").strip()
            try:
                durasi_menit = max(1, int(durasi_teks)) if durasi_teks else 30
            except ValueError:
                print("Durasi tidak valid, menggunakan default 30 menit.")
                durasi_menit = 30
            daftar_ujian[token] = {
                "token": token,
                "id_dosen": id_dosen.upper(),
                "nama_ujian": nama_ujian,
                "status": "AKTIF",
                "durasi_menit": durasi_menit,
            }
            simpan_ujian(daftar_ujian)
            print(f"Ujian '{nama_ujian}' dengan token {token} ({durasi_menit} menit) berhasil dibuat (AKTIF).")
        elif pilihan == "2":
            token = input("Masukkan token ujian yang akan diubah statusnya: ").strip().upper()
            if token not in daftar_ujian or daftar_ujian[token]["id_dosen"] != id_dosen.upper():
                print("Token ujian tidak ditemukan pada akun Anda.")
                continue
            status_lama = daftar_ujian[token]["status"]
            status_baru = "NONAKTIF" if status_lama == "AKTIF" else "AKTIF"
            daftar_ujian[token]["status"] = status_baru
            simpan_ujian(daftar_ujian)
            print(f"Status ujian {token} diubah dari {status_lama} menjadi {status_baru}.")
        elif pilihan == "3":
            break
        else:
            print("Pilihan tidak valid.")


# ===== MODUL PEMBAYARAN MAHASISWA =====
def muat_pin_mahasiswa(nama_berkas="pin_mahasiswa.csv"):
    """Memuat hash PIN mahasiswa keyed by NIM."""
    return {
        baris["nim"]: {"salt": baris["salt"], "hash_pin": baris["hash_pin"]}
        for baris in _baca_csv(nama_berkas)
        if baris.get("nim") and baris.get("salt") and baris.get("hash_pin")
    }


def simpan_pin_mahasiswa(daftar_pin, nama_berkas="pin_mahasiswa.csv"):
    """Menyimpan hash PIN mahasiswa ke CSV."""
    _tulis_csv(nama_berkas, FIELD_PIN_MAHASISWA, [
        {"nim": nim, **data} for nim, data in daftar_pin.items()
    ])


def buat_hash_pin_mahasiswa(pin):
    """Membuat hash beserta salt untuk PIN mahasiswa."""
    return buat_hash_pin(pin)


def verifikasi_pin_mahasiswa(pin, data_hash):
    """Memeriksa PIN mahasiswa terhadap hash yang tersimpan."""
    return verifikasi_pin(pin, data_hash)


def muat_pin_admin(nama_berkas="pin_admin.csv"):
    """Memuat hash PIN admin dari CSV; jika belum ada, mengembalikan None."""
    for baris in _baca_csv(nama_berkas):
        if baris.get("id_admin") == "ADMIN" and baris.get("salt") and baris.get("hash_pin"):
            return {"salt": baris["salt"], "hash_pin": baris["hash_pin"]}
    return None


def simpan_pin_admin(data_hash, nama_berkas="pin_admin.csv"):
    """Menyimpan hash PIN admin ke CSV."""
    _tulis_csv(nama_berkas, FIELD_PIN_ADMIN, [{"id_admin": "ADMIN", **data_hash}])


def verifikasi_pin_admin(pin, default_pin="1234"):
    """Memverifikasi PIN admin terhadap hash tersimpan atau default_pin yang langsung di-hash."""
    tersimpan = muat_pin_admin()
    if tersimpan is None:
        if hmac.compare_digest(str(pin), str(default_pin)):
            simpan_pin_admin(buat_hash_pin(default_pin))
            return True
        return False
    return verifikasi_pin(pin, tersimpan)


def muat_sesi_ujian(nama_berkas="sesi_ujian.csv"):
    """Memuat sesi ujian aktif mahasiswa dari CSV."""
    hasil = {}
    for baris in _baca_csv(nama_berkas):
        token = baris.get("token", "").upper()
        nim = baris.get("nim", "")
        if not token or not nim:
            continue
        hasil[(token, nim)] = {
            "token": token,
            "nim": nim,
            "waktu_mulai": baris.get("waktu_mulai", ""),
            "batas_waktu": baris.get("batas_waktu", ""),
            "jawaban_json": baris.get("jawaban_json", "{}"),
            "ragu_json": baris.get("ragu_json", "{}"),
            "pelanggaran": int(baris.get("pelanggaran") or 0),
            "status": baris.get("status", "AKTIF").upper(),
        }
    return hasil


def simpan_sesi_ujian(daftar_sesi, nama_berkas="sesi_ujian.csv"):
    """Menyimpan sesi ujian mahasiswa ke CSV."""
    _tulis_csv(nama_berkas, FIELD_SESI_UJIAN, list(daftar_sesi.values()))


def muat_pembayaran(nama_berkas="pembayaran.csv"):
    """Memuat data pembayaran mahasiswa menjadi dictionary keyed by nim."""
    daftar = {}
    try:
        baris_pembayaran = _baca_csv(nama_berkas)
    except FileNotFoundError:
        return daftar
    for baris in baris_pembayaran:
        nim = baris.get("nim", "")
        if not nim:
            continue
        daftar[nim] = {
            "nim": nim,
            "nama": baris.get("nama", ""),
            "nominal": baris.get("nominal", "0"),
            "instruksi_pembayaran": baris.get(
                "instruksi_pembayaran",
                "Hubungi Admin Keuangan untuk mendapatkan instruksi pembayaran.",
            ),
            "kode_bukti": baris.get("kode_bukti", ""),
            "status": baris.get("status", "BELUM").upper(),
            "waktu_pengajuan": baris.get("waktu_pengajuan", ""),
            "waktu_konfirmasi": baris.get("waktu_konfirmasi", ""),
            "alasan_tolak": baris.get("alasan_tolak", ""),
        }
    return daftar


def simpan_pembayaran(daftar_pembayaran, nama_berkas="pembayaran.csv"):
    """Menyimpan data pembayaran mahasiswa ke CSV."""
    _tulis_csv(nama_berkas, FIELD_PEMBAYARAN, list(daftar_pembayaran.values()))


def _simpan_pembayaran_dengan_pesan(daftar_pembayaran):
    """Menyimpan pembayaran dan menampilkan kegagalan penyimpanan kepada pengguna."""
    try:
        simpan_pembayaran(daftar_pembayaran)
    except (OSError, RuntimeError) as exc:
        print(f"Gagal menyimpan data pembayaran: {exc}")
        return False
    return True


def daftarkan_peserta():
    """Mendaftarkan tagihan mahasiswa baru melalui menu Admin."""
    daftar_pembayaran = muat_pembayaran()
    nim = input("NIM baru (10 digit): ").strip()
    if not re.fullmatch(r"[0-9]{10}", nim):
        print("NIM harus terdiri dari tepat 10 digit angka.")
        return False
    if nim in daftar_pembayaran:
        print("NIM sudah terdaftar.")
        return False

    nama = input("Nama mahasiswa: ").strip()
    if not nama:
        print("Nama mahasiswa tidak boleh kosong.")
        return False
    nominal = _input_int("Nominal tagihan (mis. 50000): ", minimal=1)
    daftar_pembayaran[nim] = {
        "nim": nim,
        "nama": nama,
        "nominal": str(nominal),
        "instruksi_pembayaran": (
            "Hubungi Admin Keuangan untuk mendapatkan instruksi pembayaran."
        ),
        "kode_bukti": "",
        "status": "BELUM",
        "waktu_pengajuan": "",
        "waktu_konfirmasi": "",
        "alasan_tolak": "",
    }
    if not _simpan_pembayaran_dengan_pesan(daftar_pembayaran):
        return False
    print(f"Tagihan untuk {nama} ({nim}) berhasil ditambahkan.")
    return True


def konfirmasi_pembayaran(nim, daftar_pembayaran=None):
    """Menerima nomor referensi transaksi dan menyimpan status MENUNGGU."""
    if daftar_pembayaran is None:
        daftar_pembayaran = muat_pembayaran()
    data = daftar_pembayaran.get(nim)
    if data is None:
        print("NIM belum terdaftar di sistem pembayaran.")
        return False
    if data["status"] == "LUNAS":
        print("Pembayaran sudah berstatus LUNAS.")
        return False
    if data["status"] == "MENUNGGU":
        print("Pembayaran sedang menunggu verifikasi Admin.")
        return False

    kode_bukti = input("Masukkan nomor referensi transaksi (mis. TRX-0002): ").strip()
    if not kode_bukti:
        print("Nomor referensi transaksi tidak boleh kosong.")
        return False

    data["kode_bukti"] = kode_bukti
    data["status"] = "MENUNGGU"
    data["waktu_pengajuan"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    data["waktu_konfirmasi"] = ""
    data["alasan_tolak"] = ""
    if not _simpan_pembayaran_dengan_pesan(daftar_pembayaran):
        return False
    print("Nomor referensi dikirim. Menunggu konfirmasi Admin.")
    return True


def verifikasi_pembayaran():
    """Menampilkan pengajuan yang menunggu dan mencatat keputusan Admin."""
    daftar_pembayaran = muat_pembayaran()
    menunggu = {
        nim: data
        for nim, data in daftar_pembayaran.items()
        if data["status"] == "MENUNGGU"
    }
    if not menunggu:
        print("Tidak ada pembayaran yang menunggu verifikasi.")
        return False

    print("\n=== Pembayaran Menunggu Verifikasi ===")
    for data in menunggu.values():
        print(
            f"- {data['nim']} | {data['nama']} | Rp{data['nominal']} | "
            f"Referensi: {data['kode_bukti']} | Diajukan: {data['waktu_pengajuan'] or '-'}"
        )

    nim = input("Masukkan NIM yang akan diverifikasi (Enter untuk batal): ").strip()
    if not nim:
        return False
    if nim not in menunggu:
        print("NIM tidak ditemukan dalam daftar yang menunggu verifikasi.")
        return False

    keputusan = input("Keputusan (LUNAS/DITOLAK): ").strip().upper()
    if keputusan not in {"LUNAS", "DITOLAK"}:
        print("Keputusan harus LUNAS atau DITOLAK.")
        return False

    alasan_tolak = ""
    if keputusan == "DITOLAK":
        alasan_tolak = input("Alasan penolakan (wajib): ").strip()
        if not alasan_tolak:
            print("Alasan penolakan wajib diisi.")
            return False

    data = daftar_pembayaran[nim]
    data["status"] = keputusan
    data["waktu_konfirmasi"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    data["alasan_tolak"] = alasan_tolak
    if not _simpan_pembayaran_dengan_pesan(daftar_pembayaran):
        return False
    print(f"Pembayaran {data['nama']} ({nim}) berstatus {keputusan}.")
    return True


def cek_izin_ujian(nim, daftar_pembayaran=None):
    """Mengembalikan izin ujian dan keterangan berdasarkan status pembayaran."""
    if daftar_pembayaran is None:
        daftar_pembayaran = muat_pembayaran()
    data = daftar_pembayaran.get(nim)
    if data is None:
        return False, f"NIM {nim} belum terdaftar pada data pembayaran. Hubungi Admin."

    status = data["status"]
    if status == "LUNAS":
        return True, "Pembayaran terverifikasi LUNAS. Anda boleh mengikuti ujian."
    if status == "BELUM":
        return False, "Pembayaran belum dilakukan (BELUM). Selesaikan pembayaran terlebih dahulu."
    if status == "MENUNGGU":
        return False, "Pembayaran sedang menunggu verifikasi Admin (MENUNGGU)."
    if status == "DITOLAK":
        alasan = data.get("alasan_tolak", "")
        keterangan = f" Alasan: {alasan}" if alasan else ""
        return False, f"Pembayaran ditolak (DITOLAK). Periksa bukti dan hubungi Admin.{keterangan}"
    return False, f"Status pembayaran {status} tidak dikenali. Hubungi Admin."


def cek_status_lunas(daftar_pembayaran, nim):
    """Mengembalikan True jika mahasiswa terdaftar dan status pembayaran LUNAS."""
    data = daftar_pembayaran.get(nim)
    return data is not None and data["status"] == "LUNAS"


# ===== MODUL JAWABAN ESAI & REKAP NILAI =====
def muat_jawaban_esai(nama_berkas="jawaban_esai.csv"):
    """Memuat daftar jawaban esai dari CSV."""
    hasil = []
    for baris in _baca_csv(nama_berkas):
        if not baris.get("token") or not baris.get("nim"):
            continue
        try:
            id_soal = int(baris["id_soal"])
        except ValueError:
            continue
        skor_teks = baris.get("skor", "")
        bobot_teks = baris.get("bobot", "")
        try:
            bobot = float(bobot_teks)
            if bobot <= 0:
                bobot = None
        except (TypeError, ValueError):
            bobot = None
        hasil.append({
            "token": baris["token"].upper(),
            "nim": baris["nim"],
            "id_soal": id_soal,
            "jawaban": baris.get("jawaban", ""),
            "bobot": bobot,
            "skor": float(skor_teks) if skor_teks != "" else None,
            "catatan": baris.get("catatan", ""),
        })
    return hasil


def simpan_jawaban_esai(daftar_esai, nama_berkas="jawaban_esai.csv"):
    """Menyimpan daftar jawaban esai ke CSV."""
    rows = []
    for item in daftar_esai:
        skor_str = "" if item["skor"] is None else (
            int(item["skor"]) if float(item["skor"]).is_integer() else round(float(item["skor"]), 2)
        )
        rows.append({
            "token": item["token"],
            "nim": item["nim"],
            "id_soal": item["id_soal"],
            "jawaban": item["jawaban"],
            "bobot": "" if item.get("bobot") is None else (
                int(item["bobot"]) if float(item["bobot"]).is_integer()
                else round(float(item["bobot"]), 2)
            ),
            "skor": skor_str,
            "catatan": item.get("catatan", ""),
        })
    _tulis_csv(nama_berkas, FIELD_JAWABAN_ESAI, rows)


def muat_rekap_nilai(nama_berkas="rekap_nilai.csv"):
    """Memuat rekap nilai ujian dari CSV."""
    hasil = []
    for baris in _baca_csv(nama_berkas):
        if not baris.get("token") or not baris.get("nim"):
            continue
        hasil.append({
            "token": baris["token"].upper(),
            "nim": baris["nim"],
            "nama": baris.get("nama", ""),
            "poin_pg": float(baris.get("poin_pg") or 0),
            "poin_esai": float(baris.get("poin_esai") or 0),
            "total_bobot": float(baris.get("total_bobot") or 0),
            "nilai_akhir": float(baris.get("nilai_akhir") or 0),
            "predikat": baris.get("predikat", "E"),
            "status_nilai": baris.get("status_nilai", "FINAL").upper(),
            "waktu_selesai": baris.get("waktu_selesai", ""),
        })
    return hasil


def simpan_rekap_nilai(daftar_rekap, nama_berkas="rekap_nilai.csv"):
    """Menyimpan rekap nilai ke CSV."""
    rows = []
    for r in daftar_rekap:
        rows.append({
            "token": r["token"],
            "nim": r["nim"],
            "nama": r["nama"],
            "poin_pg": int(r["poin_pg"]) if float(r["poin_pg"]).is_integer() else round(r["poin_pg"], 2),
            "poin_esai": int(r["poin_esai"]) if float(r["poin_esai"]).is_integer() else round(r["poin_esai"], 2),
            "total_bobot": int(r["total_bobot"]) if float(r["total_bobot"]).is_integer() else round(r["total_bobot"], 2),
            "nilai_akhir": round(float(r["nilai_akhir"]), 2),
            "predikat": r["predikat"],
            "status_nilai": r["status_nilai"],
            "waktu_selesai": r["waktu_selesai"],
        })
    _tulis_csv(nama_berkas, FIELD_REKAP_NILAI, rows)


def hitung_predikat(nilai_akhir):
    """Menentukan huruf mutu berdasarkan nilai akhir skala 0-100."""
    if nilai_akhir >= 85:
        return "A"
    if nilai_akhir >= 75:
        return "B"
    if nilai_akhir >= 60:
        return "C"
    if nilai_akhir >= 50:
        return "D"
    return "E"


def saran_skor_ai(jawaban, kunci, bobot):
    """Menghitung saran skor berbasis kemiripan kata kunci untuk membantu koreksi esai."""
    if not kunci.strip() or not jawaban.strip():
        return None
    kata_kunci = set(re.findall(r"[a-z0-9]+", kunci.lower()))
    kata_jawab = set(re.findall(r"[a-z0-9]+", jawaban.lower()))
    if not kata_kunci:
        return None
    rasio = len(kata_kunci & kata_jawab) / len(kata_kunci)
    return round(rasio * bobot, 2)


def perbarui_rekap_dari_esai(daftar_rekap, daftar_esai, token, nim):
    """Menghitung ulang poin esai, nilai akhir, predikat, dan status nilai mahasiswa."""
    esai_mhs = [e for e in daftar_esai if e["token"] == token and e["nim"] == nim]
    for rekap in daftar_rekap:
        if rekap["token"] == token and rekap["nim"] == nim:
            semua_dinilai = all(e["skor"] is not None for e in esai_mhs)
            poin_esai = 0.0
            for e in esai_mhs:
                if e["skor"] is None:
                    continue
                bobot = e.get("bobot")
                skor = max(0.0, float(e["skor"]))
                if bobot is not None:
                    skor = min(skor, float(bobot))
                e["skor"] = skor
                poin_esai += skor
            rekap["poin_esai"] = poin_esai
            total_bobot = rekap["total_bobot"]
            nilai_akhir = ((rekap["poin_pg"] + poin_esai) / total_bobot * 100) if total_bobot > 0 else 0.0
            nilai_akhir = min(100.0, nilai_akhir)
            rekap["nilai_akhir"] = round(nilai_akhir, 2)
            rekap["predikat"] = hitung_predikat(rekap["nilai_akhir"])
            rekap["status_nilai"] = "FINAL" if semua_dinilai else "MENUNGGU_KOREKSI"
            return True
    return False


# ===== MODUL SESI UJIAN MAHASISWA =====
def proses_login(daftar_token_valid, maksimal_percobaan=3):
    """Memvalidasi token ujian mahasiswa dengan batas percobaan."""
    percobaan = 0
    while percobaan < maksimal_percobaan:
        token = input("Masukkan kode token ujian: ").strip().upper()
        if validasi_token(token, daftar_token_valid):
            print("Token valid, selamat mengerjakan ujian!")
            return token
        percobaan += 1
        sisa = maksimal_percobaan - percobaan
        if sisa > 0:
            print(f"Token salah atau tidak aktif. Sisa percobaan: {sisa}")
        else:
            print("Batas percobaan token terlampaui. Akses ditolak.")
    return None


def kerjakan_soal(soal, nomor_urut):
    """Menampilkan satu soal (PG atau ESAI) dan meminta jawaban mahasiswa."""
    print(f"\nSoal {nomor_urut} [{soal['jenis']} | Bobot: {soal['bobot']}]: {soal['pertanyaan']}")
    if soal["jenis"] == "PG":
        for label in ["A", "B", "C", "D"]:
            print(f"  {label}. {soal['opsi'].get(label, '')}")
        jawaban = input("Jawaban Anda (A/B/C/D): ").strip().upper()
        while jawaban not in ["A", "B", "C", "D"]:
            print("Jawaban tidak valid, harus A, B, C, atau D.")
            jawaban = input("Jawaban Anda (A/B/C/D): ").strip().upper()
        return jawaban

    jawaban = input("Jawaban Esai Anda: ").strip()
    while not jawaban:
        print("Jawaban esai tidak boleh kosong.")
        jawaban = input("Jawaban Esai Anda: ").strip()
    return jawaban


def jalankan_sesi_ujian(bank_soal, token="LATIHAN", nim="-", nama_mahasiswa="-"):
    """Menjalankan sesi ujian, menghitung nilai PG, dan menyimpan esai serta rekap."""
    jawaban_mahasiswa = []
    poin_pg = 0
    total_bobot = 0
    ada_esai = False
    daftar_esai = muat_jawaban_esai()

    print(f"\nUjian dimulai. Jumlah soal: {len(bank_soal)}")
    for nomor, soal in enumerate(bank_soal, start=1):
        jawaban = kerjakan_soal(soal, nomor)
        bobot = soal.get("bobot", 10)
        total_bobot += bobot
        jawaban_mahasiswa.append({
            "id_soal": soal["id_soal"],
            "jenis": soal["jenis"],
            "jawaban": jawaban,
            "kunci": soal["kunci"],
            "bobot": bobot,
        })
        if soal["jenis"] == "PG":
            if jawaban == soal["kunci"].upper():
                poin_pg += bobot
        else:
            ada_esai = True
            daftar_esai.append({
                "token": token.upper(),
                "nim": nim,
                "id_soal": soal["id_soal"],
                "jawaban": jawaban,
                "bobot": bobot,
                "skor": None,
                "catatan": "",
            })

    nilai_akhir = round((poin_pg / total_bobot * 100), 2) if total_bobot > 0 else 0.0
    nilai_akhir = min(100.0, nilai_akhir)
    status_nilai = "MENUNGGU_KOREKSI" if ada_esai else "FINAL"
    rekap_baru = {
        "token": token.upper(),
        "nim": nim,
        "nama": nama_mahasiswa,
        "poin_pg": poin_pg,
        "poin_esai": 0,
        "total_bobot": total_bobot,
        "nilai_akhir": nilai_akhir,
        "predikat": hitung_predikat(nilai_akhir),
        "status_nilai": status_nilai,
        "waktu_selesai": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    if ada_esai:
        simpan_jawaban_esai(daftar_esai)

    daftar_rekap = muat_rekap_nilai()
    daftar_rekap.append(rekap_baru)
    simpan_rekap_nilai(daftar_rekap)

    print("\nSeluruh soal telah dijawab. Ujian selesai.")
    print(f"Poin Pilihan Ganda : {poin_pg}")
    if ada_esai:
        print("Jawaban esai telah disimpan dan menunggu koreksi dosen.")
    print(f"Nilai Sementara/Akhir: {rekap_baru['nilai_akhir']} (Predikat: {rekap_baru['predikat']}, Status: {status_nilai})")
    return jawaban_mahasiswa


def koreksi_esai_dosen(id_dosen, bank_soal):
    """Menampilkan jawaban esai pada ujian milik dosen dan menyimpan nilai koreksi."""
    daftar_ujian = muat_ujian()
    token_dosen = {u["token"] for u in daftar_ujian.values() if u["id_dosen"] == id_dosen.upper()}
    soal_map = {s["id_soal"]: s for s in bank_soal}

    daftar_esai = muat_jawaban_esai()
    daftar_rekap = muat_rekap_nilai()

    target = [
        e for e in daftar_esai
        if e["token"] in token_dosen or (
            e["id_soal"] in soal_map and soal_map[e["id_soal"]]["id_dosen"] == id_dosen.upper()
        )
    ]

    if not target:
        print("\nBelum ada jawaban esai untuk ujian Anda.")
        return

    belum_dinilai = [e for e in target if e["skor"] is None]
    print(f"\n=== Koreksi Jawaban Esai (Total: {len(target)}, Belum dinilai: {len(belum_dinilai)}) ===")
    mode = input("Tampilkan hanya yang belum dinilai? (y/n) [y]: ").strip().lower() or "y"
    daftar_tampil = belum_dinilai if mode == "y" else target

    if not daftar_tampil:
        print("Semua jawaban esai sudah dinilai.")
        return

    perlu_simpan = False
    for item in daftar_tampil:
        soal = soal_map.get(item["id_soal"])
        bobot = item.get("bobot")
        if bobot is None:
            bobot = soal["bobot"] if soal else 20
        pertanyaan = soal["pertanyaan"] if soal else f"Soal ID {item['id_soal']}"
        kunci = soal["kunci"] if soal else ""

        print("\n" + "-" * 50)
        print(f"Token Ujian : {item['token']} | NIM: {item['nim']}")
        print(f"Pertanyaan  : {pertanyaan} (Bobot Maks: {bobot})")
        if kunci:
            print(f"Rubrik/Kunci: {kunci}")
        print(f"Jawaban Mhs : {item['jawaban']}")
        saran = saran_skor_ai(item["jawaban"], kunci, bobot)
        if saran is not None:
            print(f"Saran Skor (AI Keyword Match): {saran} / {bobot}")
        if item["skor"] is not None:
            print(f"Skor Saat Ini: {item['skor']} | Catatan: {item['catatan']}")

        aksi = input("Beri nilai sekarang? (y = nilai, Enter = lewati, q = selesai): ").strip().lower()
        if aksi == "q":
            break
        if aksi != "y":
            continue

        skor = _input_int(f"Masukkan skor (0 - {bobot}): ", minimal=0, maksimal=bobot)
        catatan = input("Catatan dosen (opsional): ").strip()
        item["skor"] = skor
        item["catatan"] = catatan
        perbarui_rekap_dari_esai(daftar_rekap, daftar_esai, item["token"], item["nim"])
        perlu_simpan = True
        print("Skor tersimpan dan rekap nilai diperbarui.")

    if perlu_simpan:
        simpan_jawaban_esai(daftar_esai)
        simpan_rekap_nilai(daftar_rekap)


def lihat_rekap_nilai_dosen(id_dosen):
    """Menampilkan rekap nilai untuk seluruh ujian milik dosen tertentu."""
    daftar_ujian = muat_ujian()
    token_dosen = {u["token"]: u for u in daftar_ujian.values() if u["id_dosen"] == id_dosen.upper()}
    daftar_rekap = [r for r in muat_rekap_nilai() if r["token"] in token_dosen]

    print("\n=== Rekap Nilai Ujian ===")
    if not daftar_rekap:
        print("Belum ada data nilai untuk ujian Anda.")
        return

    for r in daftar_rekap:
        nama_ujian = token_dosen[r["token"]]["nama_ujian"]
        print(
            f"[{r['token']} - {nama_ujian}] {r['nim']} ({r['nama']}) | "
            f"PG: {r['poin_pg']} | Esai: {r['poin_esai']} | Total Bobot: {r['total_bobot']} | "
            f"Nilai: {r['nilai_akhir']} ({r['predikat']}) | Status: {r['status_nilai']}"
        )


# ===== MENU =====
def menu_kelola_bank_soal(id_dosen=None):
    """Menu interaktif CRUD bank soal (mendukung mode dosen maupun standalone)."""
    bank_soal = muat_bank_soal()
    while True:
        print("\n=== Menu Kelola Bank Soal ===")
        print("1. Tambah Soal")
        print("2. Lihat Semua Soal")
        print("3. Ubah Soal")
        print("4. Hapus Soal")
        print("5. Cari Soal")
        print("6. Impor Soal Contoh")
        print("7. Simpan dan Kembali")
        pilihan = input("Pilih menu: ").strip()

        soal_terlihat = soal_milik_dosen(bank_soal, id_dosen) if id_dosen else bank_soal

        if pilihan == "1":
            bank_soal = tambah_soal(bank_soal, id_dosen or "D01")
        elif pilihan == "2":
            tampilkan_semua_soal(soal_terlihat)
        elif pilihan == "3":
            id_soal = _input_int("ID soal: ", minimal=1)
            bank_soal = ubah_soal(bank_soal, id_soal, id_dosen=id_dosen)
        elif pilihan == "4":
            id_soal = _input_int("ID soal: ", minimal=1)
            bank_soal = hapus_soal(bank_soal, id_soal, id_dosen=id_dosen)
        elif pilihan == "5":
            kata_kunci = input("Kata kunci: ").strip()
            cari_soal(soal_terlihat, kata_kunci)
        elif pilihan == "6":
            jumlah = impor_soal_contoh(bank_soal, id_dosen or "D01")
            print(f"Berhasil mengimpor {jumlah} soal contoh.")
        elif pilihan == "7":
            simpan_bank_soal(bank_soal)
            print("Bank soal tersimpan.")
            break
        else:
            print("Pilihan tidak valid, coba lagi.")


def menu_dosen(id_dosen):
    """Menu utama untuk peran Dosen."""
    while True:
        print(f"\n=== MENU DOSEN ({id_dosen}) ===")
        print("1. Kelola Bank Soal")
        print("2. Kelola Ujian & Token")
        print("3. Koreksi Jawaban Esai")
        print("4. Lihat Rekap Nilai Ujian")
        print("5. Keluar ke Menu Utama")
        pilihan = input("Pilih menu: ").strip()

        if pilihan == "1":
            menu_kelola_bank_soal(id_dosen=id_dosen)
        elif pilihan == "2":
            daftar_ujian = muat_ujian()
            kelola_ujian_dosen(id_dosen, daftar_ujian)
        elif pilihan == "3":
            bank_soal = muat_bank_soal()
            koreksi_esai_dosen(id_dosen, bank_soal)
        elif pilihan == "4":
            lihat_rekap_nilai_dosen(id_dosen)
        elif pilihan == "5":
            break
        else:
            print("Pilihan tidak valid.")


def menu_mahasiswa():
    """Menu utama untuk peran Mahasiswa."""
    while True:
        print("\n=== MENU MAHASISWA ===")
        print("1. Mulai Ujian dengan Token")
        print("2. Cek Status Pembayaran & Kirim Kode Bukti")
        print("3. Lihat Nilai Ujian Saya")
        print("4. Kembali ke Menu Utama")
        pilihan = input("Pilih menu: ").strip()

        if pilihan == "1":
            nim = input("Masukkan NIM: ").strip()
            daftar_pembayaran = muat_pembayaran()
            boleh_ujian, pesan_izin = cek_izin_ujian(nim, daftar_pembayaran)
            if not boleh_ujian:
                print(pesan_izin)
                continue
            data_bayar = daftar_pembayaran[nim]

            daftar_ujian = muat_ujian()
            token_valid = muat_token_valid()
            token = proses_login(token_valid)
            if not token:
                continue

            daftar_rekap = muat_rekap_nilai()
            if any(r["token"] == token and r["nim"] == nim for r in daftar_rekap):
                print(f"Anda ({nim}) sudah pernah menyelesaikan ujian dengan token {token}.")
                continue

            bank_soal = muat_bank_soal()
            if token in daftar_ujian:
                ujian = daftar_ujian[token]
                if ujian["status"] != "AKTIF":
                    print(f"Ujian {ujian['nama_ujian']} ({token}) sedang NONAKTIF.")
                    continue
                soal_ujian = soal_milik_dosen(bank_soal, ujian["id_dosen"])
                print(f"Ujian: {ujian['nama_ujian']}")
            else:
                soal_ujian = bank_soal
                print(f"Menggunakan token latihan/umum ({token}).")

            if not soal_ujian:
                print("Bank soal untuk ujian ini masih kosong. Hubungi dosen.")
                continue

            jalankan_sesi_ujian(soal_ujian, token=token, nim=nim, nama_mahasiswa=data_bayar["nama"])

        elif pilihan == "2":
            nim = input("Masukkan NIM: ").strip()
            daftar_pembayaran = muat_pembayaran()
            if nim not in daftar_pembayaran:
                print("NIM belum terdaftar di sistem pembayaran.")
                continue
            data = daftar_pembayaran[nim]
            print(
                f"NIM: {data['nim']} | Nama: {data['nama']} | Nominal: Rp{data['nominal']} | "
                f"Status: {data['status']} | Referensi transaksi: {data['kode_bukti'] or '-'}"
            )
            print(
                "Instruksi pembayaran: "
                f"{data.get('instruksi_pembayaran') or 'Hubungi Admin Keuangan.'}"
            )
            if data["status"] == "DITOLAK":
                print(
                    "Alasan penolakan: "
                    f"{data.get('alasan_tolak') or 'Hubungi Admin untuk penjelasan.'}"
                )
            if data["status"] != "LUNAS":
                if data["status"] == "MENUNGGU":
                    print("Pembayaran sedang menunggu verifikasi Admin.")
                    continue
                ajukan = input("Ingin mengirim/memperbarui nomor referensi transaksi? (y/n): ").strip().lower()
                if ajukan == "y":
                    konfirmasi_pembayaran(nim, daftar_pembayaran)

        elif pilihan == "3":
            nim = input("Masukkan NIM: ").strip()
            nilai_saya = [r for r in muat_rekap_nilai() if r["nim"] == nim]
            if not nilai_saya:
                print("Belum ada riwayat nilai untuk NIM tersebut.")
                continue
            print(f"\n=== Riwayat Nilai NIM {nim} ===")
            for r in nilai_saya:
                print(
                    f"Token: {r['token']} | PG: {r['poin_pg']} | Esai: {r['poin_esai']} | "
                    f"Nilai Akhir: {r['nilai_akhir']} ({r['predikat']}) | Status: {r['status_nilai']}"
                )

        elif pilihan == "4":
            break
        else:
            print("Pilihan tidak valid.")


def kelola_tagihan():
    """Mengubah tagihan yang belum lunas atau membatalkan tagihan tanpa pengajuan."""
    daftar_pembayaran = muat_pembayaran()
    dapat_diubah = {
        nim: data
        for nim, data in daftar_pembayaran.items()
        if data["status"] in {"BELUM", "DITOLAK"}
    }
    if not dapat_diubah:
        print("Tidak ada tagihan yang dapat diubah.")
        return False

    print("\n=== Tagihan yang Dapat Diubah ===")
    for data in dapat_diubah.values():
        print(f"- {data['nim']} | {data['nama']} | Rp{data['nominal']} | {data['status']}")
    nim = input("NIM tagihan (Enter untuk batal): ").strip()
    if not nim:
        return False
    if nim not in dapat_diubah:
        print("NIM tidak ditemukan atau tagihan sedang diproses/sudah LUNAS.")
        return False

    data = dapat_diubah[nim]
    if data["status"] == "BELUM":
        aksi = input("Pilih 1 untuk ubah, 2 untuk batalkan: ").strip()
    else:
        aksi = input("Pilih 1 untuk ubah tagihan yang ditolak: ").strip()

    if aksi == "2" and data["status"] == "BELUM" and not data["kode_bukti"]:
        yakin = input("Batalkan tagihan ini? (y/n): ").strip().lower()
        if yakin != "y":
            return False
        del daftar_pembayaran[nim]
        if not _simpan_pembayaran_dengan_pesan(daftar_pembayaran):
            return False
        print(f"Tagihan {nim} dibatalkan.")
        return True
    if aksi != "1":
        if data["status"] == "DITOLAK" and aksi == "2":
            print("Tagihan DITOLAK tidak dapat dibatalkan agar riwayatnya tetap tersimpan.")
        else:
            print("Pilihan tidak valid.")
        return False

    nama = input(f"Nama [{data['nama']}] (Enter untuk tetap): ").strip() or data["nama"]
    nominal_teks = input(
        f"Nominal [{data['nominal']}] (Enter untuk tetap): "
    ).strip()
    if nominal_teks:
        if not nominal_teks.isascii() or not nominal_teks.isdigit() or int(nominal_teks) <= 0:
            print("Nominal harus berupa bilangan bulat lebih besar dari 0.")
            return False
        data["nominal"] = str(int(nominal_teks))
    instruksi = input(
        f"Instruksi [{data['instruksi_pembayaran']}] (Enter untuk tetap): "
    ).strip()
    if instruksi:
        data["instruksi_pembayaran"] = instruksi
    data["nama"] = nama
    if not _simpan_pembayaran_dengan_pesan(daftar_pembayaran):
        return False
    print(f"Tagihan {nim} berhasil diperbarui.")
    return True


def menu_admin():
    """Menu utama untuk peran Admin (pembayaran, akun dosen, monitoring ujian)."""
    while True:
        print("\n=== MENU ADMIN ===")
        print("1. Lihat & Konfirmasi Pembayaran Mahasiswa")
        print("2. Tambah Data Tagihan Mahasiswa")
        print("3. Ubah atau Batalkan Tagihan")
        print("4. Kelola Akun Dosen")
        print("5. Lihat Semua Ujian & Rekap Nilai")
        print("6. Kembali ke Menu Utama")
        pilihan = input("Pilih menu: ").strip()

        if pilihan == "1":
            verifikasi_pembayaran()

        elif pilihan == "2":
            daftarkan_peserta()

        elif pilihan == "3":
            kelola_tagihan()

        elif pilihan == "4":
            daftar_dosen = muat_akun_dosen()
            print("\n=== Daftar Akun Dosen ===")
            for d in daftar_dosen.values():
                print(f"- {d['id_dosen']} | {d['nama']}")
            tambah = input("Tambah akun dosen baru? (y/n): ").strip().lower()
            if tambah == "y":
                id_baru = input("ID Dosen (mis. D03): ").strip().upper()
                if not id_baru or id_baru in daftar_dosen:
                    print("ID kosong atau sudah terdaftar.")
                    continue
                nama = input("Nama dosen: ").strip()
                pin = input("PIN (4 digit): ").strip()
                daftar_dosen[id_baru] = {"id_dosen": id_baru, "nama": nama, "pin": pin}
                simpan_akun_dosen(daftar_dosen)
                print(f"Akun dosen {nama} ({id_baru}) berhasil ditambahkan.")

        elif pilihan == "5":
            print("\n=== Daftar Ujian ===")
            for u in muat_ujian().values():
                print(f"- {u['token']} | Dosen: {u['id_dosen']} | {u['nama_ujian']} | {u['status']}")
            print("\n=== Rekap Nilai Global ===")
            rekap = muat_rekap_nilai()
            if not rekap:
                print("Belum ada data nilai.")
            for r in rekap:
                print(
                    f"- {r['token']} | {r['nim']} ({r['nama']}) | "
                    f"Nilai: {r['nilai_akhir']} ({r['predikat']}) | {r['status_nilai']}"
                )

        elif pilihan == "6":
            break
        else:
            print("Pilihan tidak valid.")


def menu_utama():
    """Menu utama CBT-AI: mengarahkan pengguna ke menu sesuai perannya."""
    while True:
        print("\n==============================")
        print("      SISTEM CBT-AI TERPADU   ")
        print("==============================")
        print("1. Masuk sebagai Dosen")
        print("2. Masuk sebagai Mahasiswa")
        print("3. Masuk sebagai Admin")
        print("4. Keluar")
        pilihan = input("Pilih peran (1-4): ").strip()

        if pilihan == "1":
            daftar_dosen = muat_akun_dosen()
            if not daftar_dosen:
                print("Data akun dosen belum tersedia.")
                continue
            id_dosen = login_dosen(daftar_dosen)
            if id_dosen:
                menu_dosen(id_dosen)
        elif pilihan == "2":
            menu_mahasiswa()
        elif pilihan == "3":
            menu_admin()
        elif pilihan == "4":
            print("Terima kasih telah menggunakan CBT-AI.")
            break
        else:
            print("Pilihan tidak valid, silakan pilih 1-4.")


if __name__ == "__main__":
    menu_utama()
