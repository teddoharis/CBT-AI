import json
import logging
import mimetypes
import os
import re
import secrets
import threading
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import cbt_ai

WEB_DIR = os.path.join(cbt_ai.BASE_DIR, "web")
ADMIN_ID = "ADMIN"
ADMIN_DEFAULT_PIN = "1234"
TOKEN_PATTERN = re.compile(r"[A-Z0-9]{6,10}")
NIM_PATTERN = re.compile(r"[0-9]{10}")

_SESSION_LOCK = threading.Lock()
SESSIONS = {}
LOGGER = logging.getLogger(__name__)


def _buat_sesi_auth(role, user_id):
    """Membuat token sesi acak dan menyimpan peran serta ID penggunanya."""
    token = secrets.token_urlsafe(32)
    with _SESSION_LOCK:
        SESSIONS[token] = {
            "role": role,
            "user_id": user_id,
            "created_at": datetime.now().isoformat(),
        }
    return token


def _hapus_sesi_auth(token):
    """Menghapus sesi autentikasi jika token tersebut masih terdaftar."""
    if not token:
        return
    with _SESSION_LOCK:
        SESSIONS.pop(token, None)


def _ambil_sesi_auth(headers):
    """Mengambil token Bearer dan salinan sesi dari header HTTP."""
    auth = headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None, None
    token = auth[7:].strip()
    if not token:
        return None, None
    with _SESSION_LOCK:
        sesi = SESSIONS.get(token)
        return token, (dict(sesi) if sesi else None)


def _bobot_valid(data, default):
    """Memvalidasi bobot soal sebagai bilangan bulat dalam rentang 1–100."""
    nilai = data.get("bobot")
    if nilai is None or nilai == "":
        return default
    if isinstance(nilai, bool):
        return None
    if isinstance(nilai, float) and not nilai.is_integer():
        return None
    if isinstance(nilai, str) and not re.fullmatch(r"[0-9]+", nilai.strip()):
        return None
    try:
        bobot = int(nilai)
    except (TypeError, ValueError):
        return None
    return bobot if 1 <= bobot <= 100 else None


def _nominal_pembayaran_valid(nilai):
    """Mengembalikan nominal positif yang valid atau None untuk input tidak sah."""
    if isinstance(nilai, bool):
        return None
    if not isinstance(nilai, (int, str)):
        return None
    try:
        teks = str(nilai).strip()
        if not re.fullmatch(r"[0-9]+", teks):
            return None
        nominal = int(teks)
    except (TypeError, ValueError):
        return None
    return nominal if nominal > 0 else None


def _parse_iso_datetime(teks):
    """Mengubah waktu ISO menjadi format input tanggal, atau None jika tidak valid."""
    nilai = str(teks or "").strip()
    if not nilai:
        return ""
    try:
        dt = datetime.fromisoformat(nilai.replace(" ", "T"))
        return dt.strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def _strip_kunci_soal(soal):
    """Menyalin soal tanpa kunci jawaban untuk dikirim ke pengguna."""
    salinan = dict(soal)
    salinan.pop("kunci", None)
    return salinan


def _kumpulkan_state(sesi=None):
    """Mengambil ringkasan data CBT-AI yang difilter sesuai peran pengguna."""
    dosen_map = cbt_ai.muat_akun_dosen()
    dosen_publik = [
        {"id_dosen": d["id_dosen"], "nama": d["nama"]}
        for d in dosen_map.values()
    ]

    bank_soal = cbt_ai.muat_bank_soal()
    ujian_map = cbt_ai.muat_ujian()
    pembayaran_map = cbt_ai.muat_pembayaran()
    jawaban_esai = cbt_ai.muat_jawaban_esai()
    rekap_nilai = cbt_ai.muat_rekap_nilai()

    token_ujian = set(ujian_map.keys())
    token_fallback = [
        tok for tok in cbt_ai.muat_token_valid()
        if tok not in token_ujian
    ]

    metrics = {
        "total_soal": len(bank_soal),
        "total_ujian": len(ujian_map),
        "total_dosen": len(dosen_publik),
        "total_mahasiswa": len(pembayaran_map),
    }

    role = sesi["role"] if sesi else None
    user_id = sesi["user_id"] if sesi else None

    if role == "admin":
        return {
            "metrics": metrics,
            "dosen": dosen_publik,
            "bank_soal": bank_soal,
            "ujian": list(ujian_map.values()),
            "token_fallback": token_fallback,
            "pembayaran": list(pembayaran_map.values()),
            "jawaban_esai": jawaban_esai,
            "rekap_nilai": rekap_nilai,
        }

    if role == "dosen":
        soal_terfilter = [
            s if s["id_dosen"].upper() == user_id else _strip_kunci_soal(s)
            for s in bank_soal
        ]
        return {
            "metrics": metrics,
            "dosen": dosen_publik,
            "bank_soal": soal_terfilter,
            "ujian": list(ujian_map.values()),
            "token_fallback": token_fallback,
            "pembayaran": [
                {"nim": p["nim"], "nama": p["nama"]}
                for p in pembayaran_map.values()
            ],
            "jawaban_esai": jawaban_esai,
            "rekap_nilai": rekap_nilai,
        }

    if role == "mahasiswa":
        pembayaran_saya = (
            [pembayaran_map[user_id]] if user_id in pembayaran_map else []
        )
        rekap_saya = [r for r in rekap_nilai if r["nim"] == user_id]
        esai_saya = [e for e in jawaban_esai if e["nim"] == user_id]
        return {
            "metrics": metrics,
            "dosen": dosen_publik,
            "bank_soal": [_strip_kunci_soal(s) for s in bank_soal],
            "ujian": list(ujian_map.values()),
            "token_fallback": [],
            "pembayaran": pembayaran_saya,
            "jawaban_esai": esai_saya,
            "rekap_nilai": rekap_saya,
        }

    return {
        "metrics": metrics,
        "dosen": dosen_publik,
        "bank_soal": [],
        "ujian": list(ujian_map.values()),
        "token_fallback": [],
        "pembayaran": [],
        "jawaban_esai": [],
        "rekap_nilai": [],
    }


def _pilih_soal_ujian(token, daftar_ujian, bank_soal):
    """Memilih soal dan metadata ujian, atau mengembalikan status serta pesan error."""
    if token in daftar_ujian:
        ujian = daftar_ujian[token]
        ok, pesan = cbt_ai.cek_jadwal_ujian(ujian)
        if not ok:
            return None, None, HTTPStatus.FORBIDDEN, pesan
        return cbt_ai.soal_milik_dosen(bank_soal, ujian["id_dosen"]), ujian, None, ""
    if cbt_ai.validasi_token(token, cbt_ai.muat_token_valid()):
        ujian_latihan = {
            "token": token,
            "id_dosen": "",
            "nama_ujian": f"Ujian Latihan ({token})",
            "status": "AKTIF",
            "durasi_menit": 30,
            "waktu_mulai": "",
            "waktu_selesai": "",
            "boleh_review": True,
        }
        return bank_soal, ujian_latihan, None, ""
    return None, None, HTTPStatus.BAD_REQUEST, "Token ujian tidak valid."


class CBTRequestHandler(BaseHTTPRequestHandler):
    """Handler HTTP untuk menyajikan antarmuka web dan API CSV CBT-AI."""

    def log_message(self, format, *args):
        """Menonaktifkan log bawaan HTTP server untuk setiap permintaan."""
        return

    def _send_json(self, status, payload):
        """Mengirim payload JSON dengan status HTTP dan header tanpa cache."""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        """Membaca dan mendekode body permintaan JSON."""
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError as exc:
            raise ValueError("Content-Length tidak valid.") from exc
        if length < 0:
            raise ValueError("Content-Length tidak boleh negatif.")
        if length <= 0:
            return {}
        try:
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Body harus berupa JSON UTF-8 yang valid.") from exc
        if not isinstance(data, dict):
            raise ValueError("Payload JSON harus berupa object.")
        return data

    def _save_payment_data(self, daftar):
        """Menyimpan data pembayaran atau mengirim respons error yang terkontrol."""
        try:
            cbt_ai.simpan_pembayaran(daftar)
        except (OSError, RuntimeError):
            LOGGER.exception("Gagal menyimpan data pembayaran.")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "Data pembayaran gagal disimpan."},
            )
            return False
        return True

    def _load_payment_data(self):
        """Memuat data pembayaran atau mengirim respons error yang terkontrol."""
        try:
            return cbt_ai.muat_pembayaran()
        except (OSError, RuntimeError):
            LOGGER.exception("Gagal memuat data pembayaran.")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "Data pembayaran gagal dimuat."},
            )
            return None

    def _send_payment_state(self, status, sesi):
        """Mengirim state terbaru atau melaporkan kegagalan memuat state."""
        try:
            state = _kumpulkan_state(sesi)
        except (OSError, RuntimeError):
            LOGGER.exception("Data pembayaran tersimpan, tetapi state gagal dimuat.")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "Data tersimpan, tetapi state terbaru gagal dimuat."},
            )
            return False
        self._send_json(status, {"state": state})
        return True

    def _require_role(self, *allowed_roles):
        """Memastikan permintaan memiliki sesi aktif dengan peran yang diizinkan."""
        _, sesi = _ambil_sesi_auth(self.headers)
        if sesi is None:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sesi login diperlukan atau telah berakhir."})
            return None
        if allowed_roles and sesi["role"] not in allowed_roles:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Anda tidak memiliki izin untuk aksi ini."})
            return None
        return sesi

    def _serve_static(self, rel_path):
        """Menyajikan berkas web setelah memastikan path tetap di dalam direktori web."""
        clean_path = rel_path.lstrip("/")
        if clean_path in ("", "index.html"):
            clean_path = "body.html"
        elif clean_path.startswith("web/"):
            clean_path = clean_path[4:]

        web_root = os.path.abspath(WEB_DIR)
        full_path = os.path.abspath(os.path.join(web_root, clean_path))
        try:
            within_web_root = os.path.normcase(os.path.commonpath([web_root, full_path])) == os.path.normcase(web_root)
        except ValueError:
            within_web_root = False
        if not within_web_root or not os.path.isfile(full_path):
            self.send_error(HTTPStatus.NOT_FOUND, "Berkas tidak ditemukan")
            return

        ctype, _ = mimetypes.guess_type(full_path)
        with open(full_path, "rb") as f:
            data = f.read()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """Menangani permintaan GET untuk state API dan berkas antarmuka web."""
        parsed = urlparse(self.path)
        if parsed.path == "/api/state":
            _, sesi = _ambil_sesi_auth(self.headers)
            self._send_json(HTTPStatus.OK, _kumpulkan_state(sesi))
            return

        if parsed.path == "/api/mahasiswa/review":
            sesi = self._require_role("mahasiswa")
            if not sesi:
                return
            qs = parse_qs(parsed.query)
            token = (qs.get("token", [""])[0] or "").strip().upper()
            if not token:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Token ujian wajib diisi."})
                return

            nim = sesi["user_id"]
            rekap_saya = next(
                (r for r in cbt_ai.muat_rekap_nilai() if r["token"] == token and r["nim"] == nim),
                None,
            )
            if not rekap_saya:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Riwayat ujian tidak ditemukan."})
                return

            daftar_ujian = cbt_ai.muat_ujian()
            ujian = daftar_ujian.get(token)
            if ujian and not ujian.get("boleh_review"):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Pembahasan ujian belum dibuka oleh dosen."})
                return

            bank_soal = cbt_ai.muat_bank_soal()
            soal_ujian = cbt_ai.soal_milik_dosen(bank_soal, ujian["id_dosen"]) if ujian else bank_soal
            esai_map = {
                e["id_soal"]: e
                for e in cbt_ai.muat_jawaban_esai()
                if e["token"] == token and e["nim"] == nim
            }
            sesi_map = cbt_ai.muat_sesi_ujian()
            # Ambil jawaban tersimpan dari sesi jika ada
            jawaban_tersimpan = {}
            sesi_ujian = sesi_map.get((token, nim))
            if sesi_ujian:
                try:
                    jawaban_tersimpan = json.loads(sesi_ujian.get("jawaban_json") or "{}")
                except json.JSONDecodeError:
                    jawaban_tersimpan = {}

            items = []
            for s in soal_ujian:
                esai = esai_map.get(s["id_soal"])
                items.append({
                    "id_soal": s["id_soal"],
                    "jenis": s["jenis"],
                    "pertanyaan": s["pertanyaan"],
                    "opsi": s.get("opsi", {}),
                    "kunci": s.get("kunci", ""),
                    "bobot": s.get("bobot", 10),
                    "jawaban_mahasiswa": esai["jawaban"] if esai else jawaban_tersimpan.get(str(s["id_soal"]), ""),
                    "skor_esai": esai["skor"] if esai else None,
                    "catatan_dosen": esai["catatan"] if esai else "",
                })

            self._send_json(HTTPStatus.OK, {
                "token": token,
                "nama_ujian": ujian["nama_ujian"] if ujian else f"Ujian Latihan ({token})",
                "rekap": rekap_saya,
                "items": items,
            })
            return

        self._serve_static(unquote(parsed.path))

    def do_POST(self):
        """Menangani login dan operasi API yang membuat atau mengubah data CBT."""
        parsed = urlparse(self.path)
        try:
            data = self._read_json()
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Header atau payload JSON tidak valid."})
            return

        path = parsed.path

        if path == "/api/logout":
            token_auth, _ = _ambil_sesi_auth(self.headers)
            _hapus_sesi_auth(token_auth)
            self._send_json(HTTPStatus.OK, {"message": "Berhasil keluar."})
            return

        if path == "/api/admin/login":
            id_admin = str(data.get("id_admin", "")).strip().upper()
            pin = str(data.get("pin", "")).strip()
            if id_admin != ADMIN_ID or not pin or not cbt_ai.verifikasi_pin_admin(pin, ADMIN_DEFAULT_PIN):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "ID Admin atau PIN Admin salah."})
                return
            token_auth = _buat_sesi_auth("admin", ADMIN_ID)
            self._send_json(HTTPStatus.OK, {
                "token": token_auth,
                "role": "admin",
                "state": _kumpulkan_state({"role": "admin", "user_id": ADMIN_ID}),
            })
            return

        if path == "/api/admin/pin":
            sesi = self._require_role("admin")
            if not sesi:
                return
            pin_lama = str(data.get("current_pin", "")).strip()
            pin_baru = str(data.get("new_pin", "")).strip()
            if not pin_baru.isdigit() or not 4 <= len(pin_baru) <= 12:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "PIN Admin baru harus 4 sampai 12 angka."})
                return
            if not cbt_ai.verifikasi_pin_admin(pin_lama, ADMIN_DEFAULT_PIN):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "PIN Admin saat ini salah."})
                return
            cbt_ai.simpan_pin_admin(cbt_ai.buat_hash_pin(pin_baru))
            self._send_json(HTTPStatus.OK, {"message": "PIN Admin berhasil diperbarui."})
            return

        if path == "/api/admin/ujian/reset":
            sesi = self._require_role("admin")
            if not sesi:
                return
            admin_pin = str(data.get("admin_pin", "")).strip()
            if not cbt_ai.verifikasi_pin_admin(admin_pin, ADMIN_DEFAULT_PIN):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "PIN Admin tidak sesuai."})
                return

            nim = str(data.get("nim", "")).strip()
            token = str(data.get("token", "")).strip().upper()
            if not nim or not token:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "NIM dan token wajib diisi."})
                return

            daftar_rekap = cbt_ai.muat_rekap_nilai()
            if not any(r["nim"] == nim and r["token"] == token for r in daftar_rekap):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hasil ujian mahasiswa tidak ditemukan."})
                return

            daftar_esai = cbt_ai.muat_jawaban_esai()
            daftar_rekap = [r for r in daftar_rekap if not (r["nim"] == nim and r["token"] == token)]
            daftar_esai = [e for e in daftar_esai if not (e["nim"] == nim and e["token"] == token)]
            cbt_ai.simpan_jawaban_esai(daftar_esai)
            cbt_ai.simpan_rekap_nilai(daftar_rekap)

            sesi_map = cbt_ai.muat_sesi_ujian()
            if (token, nim) in sesi_map:
                sesi_map.pop((token, nim), None)
                cbt_ai.simpan_sesi_ujian(sesi_map)

            self._send_json(HTTPStatus.OK, {"state": _kumpulkan_state(sesi)})
            return

        if path == "/api/mahasiswa/login":
            nim = str(data.get("nim", "")).strip()
            pin = str(data.get("pin", "")).strip()
            daftar_pembayaran = cbt_ai.muat_pembayaran()
            if not nim or not pin or nim not in daftar_pembayaran:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "NIM atau PIN mahasiswa salah."})
                return

            daftar_pin = cbt_ai.muat_pin_mahasiswa()
            pin_tersimpan = daftar_pin.get(nim)
            valid = (
                cbt_ai.verifikasi_pin_mahasiswa(pin, pin_tersimpan)
                if pin_tersimpan
                else pin == nim[::-1]
            )
            if not valid:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "NIM atau PIN mahasiswa salah."})
                return

            mahasiswa = daftar_pembayaran[nim]
            token_auth = _buat_sesi_auth("mahasiswa", nim)
            sesi = {"role": "mahasiswa", "user_id": nim}
            self._send_json(HTTPStatus.OK, {
                "token": token_auth,
                "mahasiswa": {"nim": nim, "nama": mahasiswa["nama"]},
                "state": _kumpulkan_state(sesi),
            })
            return

        if path == "/api/mahasiswa/pin":
            sesi = self._require_role("mahasiswa")
            if not sesi:
                return
            nim = sesi["user_id"]
            pin_lama = str(data.get("current_pin", "")).strip()
            pin_baru = str(data.get("new_pin", "")).strip()
            daftar_pembayaran = cbt_ai.muat_pembayaran()
            if nim not in daftar_pembayaran:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Mahasiswa tidak ditemukan."})
                return
            if not pin_baru.isdigit() or not 4 <= len(pin_baru) <= 12:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "PIN baru harus terdiri dari 4 sampai 12 angka."})
                return

            daftar_pin = cbt_ai.muat_pin_mahasiswa()
            pin_tersimpan = daftar_pin.get(nim)
            valid = (
                cbt_ai.verifikasi_pin_mahasiswa(pin_lama, pin_tersimpan)
                if pin_tersimpan
                else pin_lama == nim[::-1]
            )
            if not valid:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "PIN saat ini tidak sesuai."})
                return
            if pin_lama == pin_baru:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "PIN baru harus berbeda dari PIN saat ini."})
                return
            for nim_lain in daftar_pembayaran:
                if nim_lain == nim:
                    continue
                pin_mahasiswa_lain = daftar_pin.get(nim_lain)
                pin_lain_cocok = (
                    cbt_ai.verifikasi_pin_mahasiswa(pin_baru, pin_mahasiswa_lain)
                    if pin_mahasiswa_lain
                    else pin_baru == nim_lain[::-1]
                )
                if pin_lain_cocok:
                    self._send_json(HTTPStatus.CONFLICT, {"error": "PIN tersebut sudah digunakan mahasiswa lain."})
                    return

            daftar_pin[nim] = cbt_ai.buat_hash_pin_mahasiswa(pin_baru)
            cbt_ai.simpan_pin_mahasiswa(daftar_pin)
            self._send_json(HTTPStatus.OK, {"message": "PIN mahasiswa berhasil diperbarui."})
            return

        if path == "/api/dosen/login":
            id_dosen = str(data.get("id_dosen", "")).strip().upper()
            pin = str(data.get("pin", "")).strip()
            daftar_dosen = cbt_ai.muat_akun_dosen()
            if id_dosen in daftar_dosen and cbt_ai.verifikasi_pin_dosen(pin, daftar_dosen[id_dosen]["pin"]):
                d = daftar_dosen[id_dosen]
                if not str(d["pin"]).startswith("pbkdf2$"):
                    d["pin"] = cbt_ai.buat_hash_pin_dosen(pin)
                    cbt_ai.simpan_akun_dosen(daftar_dosen)
                token_auth = _buat_sesi_auth("dosen", id_dosen)
                sesi = {"role": "dosen", "user_id": id_dosen}
                self._send_json(HTTPStatus.OK, {
                    "token": token_auth,
                    "dosen": {"id_dosen": d["id_dosen"], "nama": d["nama"]},
                    "state": _kumpulkan_state(sesi),
                })
            else:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "ID Dosen atau PIN salah."})
            return

        if path == "/api/soal":
            sesi = self._require_role("dosen", "admin")
            if not sesi:
                return
            bank_soal = cbt_ai.muat_bank_soal()
            jenis = str(data.get("jenis", "PG")).strip().upper()
            pertanyaan = str(data.get("pertanyaan", "")).strip()
            id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "D01")).strip().upper()
            if not pertanyaan or jenis not in ("PG", "ESAI"):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Jenis atau pertanyaan tidak valid."})
                return

            if jenis == "PG":
                opsi_raw = data.get("opsi", {})
                opsi = {h: str(opsi_raw.get(h, "")).strip() for h in ("A", "B", "C", "D")}
                if any(not opsi[h] for h in ("A", "B", "C", "D")):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Semua pilihan ganda (A, B, C, D) wajib diisi."})
                    return
                kunci = str(data.get("kunci", "")).strip().upper()
                if kunci not in ("A", "B", "C", "D"):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Kunci PG harus A, B, C, atau D."})
                    return
            else:
                opsi = {}
                kunci = str(data.get("kunci", "")).strip()

            bobot = _bobot_valid(data, 10 if jenis == "PG" else 20)
            if bobot is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Bobot harus berupa bilangan bulat 1 sampai 100."})
                return
            soal_baru = {
                "id_soal": cbt_ai.buat_id_soal_baru(bank_soal),
                "id_dosen": id_dosen,
                "jenis": jenis,
                "pertanyaan": pertanyaan,
                "opsi": opsi,
                "kunci": kunci,
                "bobot": bobot,
            }
            bank_soal.append(soal_baru)
            cbt_ai.simpan_bank_soal(bank_soal)
            self._send_json(HTTPStatus.CREATED, {"soal": soal_baru, "state": _kumpulkan_state(sesi)})
            return

        if path == "/api/soal/impor-contoh":
            sesi = self._require_role("dosen", "admin")
            if not sesi:
                return
            id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "D01")).strip().upper()
            bank_soal = cbt_ai.muat_bank_soal()
            jumlah = cbt_ai.impor_soal_contoh(bank_soal, id_dosen)
            if jumlah > 0:
                cbt_ai.simpan_bank_soal(bank_soal)
            self._send_json(HTTPStatus.OK, {"imported": jumlah, "state": _kumpulkan_state(sesi)})
            return

        if path == "/api/soal/import-csv":
            sesi = self._require_role("dosen", "admin")
            if not sesi:
                return
            csv_text = str(data.get("csv_text", "")).strip()
            if not csv_text:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Isi file CSV tidak boleh kosong."})
                return
            id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "D01")).strip().upper()
            bank_soal = cbt_ai.muat_bank_soal()
            try:
                hasil = cbt_ai.impor_soal_csv(bank_soal, id_dosen, csv_text)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if hasil["imported"] > 0:
                cbt_ai.simpan_bank_soal(bank_soal)
            self._send_json(HTTPStatus.OK, {"imported": hasil["imported"], "skipped": hasil["skipped"], "state": _kumpulkan_state(sesi)})
            return

        if path == "/api/ujian":
            sesi = self._require_role("dosen", "admin")
            if not sesi:
                return
            token = str(data.get("token", "")).strip().upper()
            id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "")).strip().upper()
            nama_ujian = str(data.get("nama_ujian", "")).strip()
            raw_durasi = data.get("durasi_menit")
            if raw_durasi is None or raw_durasi == "":
                durasi_menit = 30
            elif isinstance(raw_durasi, bool):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Durasi ujian harus berupa angka bulat."})
                return
            else:
                try:
                    durasi_menit = int(raw_durasi)
                except (TypeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Durasi ujian harus berupa angka bulat."})
                    return
            if durasi_menit < 1:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Durasi ujian minimal 1 menit."})
                return
            if not token or not id_dosen or not nama_ujian:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Token, ID dosen, dan nama ujian wajib diisi."})
                return
            if not TOKEN_PATTERN.fullmatch(token):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Token harus terdiri dari 6 sampai 10 huruf atau angka."})
                return

            waktu_mulai = _parse_iso_datetime(data.get("waktu_mulai"))
            waktu_selesai = _parse_iso_datetime(data.get("waktu_selesai"))
            if waktu_mulai is None or waktu_selesai is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Format tanggal/jam jadwal ujian tidak valid."})
                return
            if waktu_mulai and waktu_selesai and waktu_selesai <= waktu_mulai:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Waktu selesai jadwal harus lebih akhir dari waktu mulai."})
                return

            boleh_review = bool(data.get("boleh_review", False))
            daftar_ujian = cbt_ai.muat_ujian()
            if token in daftar_ujian:
                self._send_json(HTTPStatus.CONFLICT, {"error": "Token ujian sudah terdaftar."})
                return
            daftar_ujian[token] = {
                "token": token,
                "id_dosen": id_dosen,
                "nama_ujian": nama_ujian,
                "status": "AKTIF",
                "durasi_menit": durasi_menit,
                "waktu_mulai": waktu_mulai,
                "waktu_selesai": waktu_selesai,
                "boleh_review": boleh_review,
            }
            cbt_ai.simpan_ujian(daftar_ujian)
            self._send_json(HTTPStatus.CREATED, {"state": _kumpulkan_state(sesi)})
            return

        if path == "/api/pembayaran":
            sesi = self._require_role("admin")
            if not sesi:
                return
            nim = str(data.get("nim", "")).strip()
            nama = str(data.get("nama", "")).strip()
            instruksi_pembayaran = str(data.get("instruksi_pembayaran", "")).strip()
            nominal = _nominal_pembayaran_valid(data.get("nominal"))
            if (
                not NIM_PATTERN.fullmatch(nim)
                or not nama
                or not instruksi_pembayaran
                or nominal is None
            ):
                self._send_json(HTTPStatus.BAD_REQUEST, {
                    "error": (
                        "NIM harus terdiri dari tepat 10 angka, nama dan instruksi wajib diisi, "
                        "serta nominal harus lebih besar dari 0."
                    )
                })
                return
            daftar = self._load_payment_data()
            if daftar is None:
                return
            if nim in daftar:
                self._send_json(HTTPStatus.CONFLICT, {"error": "NIM sudah terdaftar di data pembayaran."})
                return
            daftar[nim] = {
                "nim": nim,
                "nama": nama,
                "nominal": nominal,
                "instruksi_pembayaran": instruksi_pembayaran,
                "kode_bukti": "",
                "status": "BELUM",
                "waktu_pengajuan": "",
                "waktu_konfirmasi": "",
                "alasan_tolak": "",
            }
            if not self._save_payment_data(daftar):
                return
            self._send_payment_state(HTTPStatus.CREATED, sesi)
            return

        if path == "/api/pembayaran/ubah":
            sesi = self._require_role("admin")
            if not sesi:
                return
            nim = str(data.get("nim", "")).strip()
            nama = str(data.get("nama", "")).strip()
            instruksi_pembayaran = str(data.get("instruksi_pembayaran", "")).strip()
            nominal = _nominal_pembayaran_valid(data.get("nominal"))
            if not NIM_PATTERN.fullmatch(nim) or not nama or not instruksi_pembayaran or nominal is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {
                    "error": "Nama, instruksi pembayaran, dan nominal positif wajib diisi."
                })
                return
            daftar = self._load_payment_data()
            if daftar is None:
                return
            if nim not in daftar:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Tagihan mahasiswa tidak ditemukan."})
                return
            if daftar[nim]["status"] not in ("BELUM", "DITOLAK"):
                self._send_json(HTTPStatus.CONFLICT, {
                    "error": "Tagihan hanya dapat diubah jika BELUM dibayar atau pengajuan terakhir DITOLAK."
                })
                return
            daftar[nim]["nama"] = nama
            daftar[nim]["nominal"] = str(nominal)
            daftar[nim]["instruksi_pembayaran"] = instruksi_pembayaran
            if not self._save_payment_data(daftar):
                return
            self._send_payment_state(HTTPStatus.OK, sesi)
            return

        if path == "/api/pembayaran/batal":
            sesi = self._require_role("admin")
            if not sesi:
                return
            nim = str(data.get("nim", "")).strip()
            daftar = self._load_payment_data()
            if daftar is None:
                return
            if nim not in daftar:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Tagihan mahasiswa tidak ditemukan."})
                return
            tagihan = daftar[nim]
            if tagihan["status"] != "BELUM" or tagihan["kode_bukti"]:
                self._send_json(HTTPStatus.CONFLICT, {
                    "error": "Tagihan hanya dapat dibatalkan sebelum mahasiswa mengajukan pembayaran."
                })
                return
            del daftar[nim]
            if not self._save_payment_data(daftar):
                return
            self._send_payment_state(HTTPStatus.OK, sesi)
            return

        if path == "/api/pembayaran/bukti":
            sesi = self._require_role("mahasiswa")
            if not sesi:
                return
            nim = sesi["user_id"]
            kode_bukti = str(data.get("kode_bukti", "")).strip()
            if not kode_bukti:
                self._send_json(HTTPStatus.BAD_REQUEST, {
                    "error": "Nomor referensi transaksi wajib diisi."
                })
                return
            daftar = self._load_payment_data()
            if daftar is None:
                return
            if nim not in daftar:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "NIM tidak ditemukan."})
                return
            if daftar[nim]["status"] not in ("BELUM", "DITOLAK"):
                self._send_json(HTTPStatus.CONFLICT, {
                    "error": "Pengajuan hanya dapat dikirim untuk tagihan BELUM atau bukti yang DITOLAK."
                })
                return
            daftar[nim]["kode_bukti"] = kode_bukti
            daftar[nim]["status"] = "MENUNGGU"
            daftar[nim]["waktu_pengajuan"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            daftar[nim]["waktu_konfirmasi"] = ""
            daftar[nim]["alasan_tolak"] = ""
            if not self._save_payment_data(daftar):
                return
            self._send_payment_state(HTTPStatus.OK, sesi)
            return

        if path == "/api/pembayaran/keputusan":
            sesi = self._require_role("admin")
            if not sesi:
                return
            nim = str(data.get("nim", "")).strip()
            status = str(data.get("status", "")).strip().upper()
            alasan_tolak = str(data.get("alasan_tolak", "")).strip()
            if status != "DITOLAK":
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Keputusan pembayaran tidak valid."})
                return
            if not alasan_tolak:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Alasan penolakan wajib diisi."})
                return
            daftar = self._load_payment_data()
            if daftar is None:
                return
            if nim not in daftar:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "NIM tidak ditemukan."})
                return
            if daftar[nim]["status"] != "MENUNGGU":
                self._send_json(HTTPStatus.CONFLICT, {"error": "Hanya bukti pembayaran yang menunggu verifikasi dapat ditolak."})
                return
            daftar[nim]["status"] = "DITOLAK"
            daftar[nim]["waktu_konfirmasi"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            daftar[nim]["alasan_tolak"] = alasan_tolak
            if not self._save_payment_data(daftar):
                return
            self._send_payment_state(HTTPStatus.OK, sesi)
            return

        if path == "/api/pembayaran/konfirmasi":
            sesi = self._require_role("admin")
            if not sesi:
                return
            nim = str(data.get("nim", "")).strip()
            daftar = self._load_payment_data()
            if daftar is None:
                return
            if nim not in daftar:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "NIM tidak ditemukan."})
                return
            if daftar[nim]["status"] != "MENUNGGU":
                self._send_json(HTTPStatus.CONFLICT, {
                    "error": "Hanya pengajuan bukti yang menunggu verifikasi dapat disetujui."
                })
                return
            if not daftar[nim]["kode_bukti"]:
                self._send_json(HTTPStatus.CONFLICT, {
                    "error": "Pengajuan tidak memiliki nomor referensi transaksi."
                })
                return
            daftar[nim]["status"] = "LUNAS"
            daftar[nim]["waktu_konfirmasi"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            daftar[nim]["alasan_tolak"] = ""
            if not self._save_payment_data(daftar):
                return
            self._send_payment_state(HTTPStatus.OK, sesi)
            return

        if path == "/api/admin/dosen":
            sesi = self._require_role("admin")
            if not sesi:
                return
            id_dosen = str(data.get("id_dosen", "")).strip().upper()
            nama = str(data.get("nama", "")).strip()
            pin = str(data.get("pin", "")).strip()
            if not id_dosen or not nama or not pin:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "ID dosen, nama, dan PIN wajib diisi."})
                return
            daftar_dosen = cbt_ai.muat_akun_dosen()
            if id_dosen in daftar_dosen:
                self._send_json(HTTPStatus.CONFLICT, {"error": "ID dosen sudah terdaftar."})
                return
            daftar_dosen[id_dosen] = {
                "id_dosen": id_dosen,
                "nama": nama,
                "pin": cbt_ai.buat_hash_pin_dosen(pin),
            }
            cbt_ai.simpan_akun_dosen(daftar_dosen)
            self._send_json(HTTPStatus.CREATED, {"state": _kumpulkan_state(sesi)})
            return

        if path == "/api/ujian/mulai":
            sesi = self._require_role("mahasiswa")
            if not sesi:
                return
            nim = sesi["user_id"]
            token = str(data.get("token", "")).strip().upper()
            if not TOKEN_PATTERN.fullmatch(token):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Token harus terdiri dari 6 sampai 10 huruf atau angka."})
                return

            daftar_bayar = cbt_ai.muat_pembayaran()
            if not cbt_ai.cek_status_lunas(daftar_bayar, nim):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Pembayaran mahasiswa belum LUNAS."})
                return

            daftar_rekap = cbt_ai.muat_rekap_nilai()
            if any(r["token"] == token and r["nim"] == nim for r in daftar_rekap):
                self._send_json(HTTPStatus.CONFLICT, {"error": "Mahasiswa sudah menyelesaikan ujian dengan token ini."})
                return

            daftar_ujian = cbt_ai.muat_ujian()
            bank_soal = cbt_ai.muat_bank_soal()
            soal_ujian, ujian, err_status, err_msg = _pilih_soal_ujian(token, daftar_ujian, bank_soal)
            if err_status is not None:
                self._send_json(err_status, {"error": err_msg})
                return
            if not soal_ujian:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Bank soal ujian masih kosong."})
                return

            now = datetime.now()
            sesi_map = cbt_ai.muat_sesi_ujian()
            kunci_sesi = (token, nim)
            sesi_aktif = sesi_map.get(kunci_sesi)
            if sesi_aktif and sesi_aktif.get("status") == "AKTIF":
                try:
                    batas_dt = datetime.fromisoformat(sesi_aktif["batas_waktu"])
                except ValueError:
                    batas_dt = now + timedelta(minutes=ujian["durasi_menit"])
                sisa_detik = max(0, int((batas_dt - now).total_seconds()))
                jawaban_saved = json.loads(sesi_aktif.get("jawaban_json") or "{}")
                ragu_saved = json.loads(sesi_aktif.get("ragu_json") or "{}")
                pelanggaran = int(sesi_aktif.get("pelanggaran") or 0)
            else:
                batas_dt = now + timedelta(minutes=ujian["durasi_menit"])
                sesi_aktif = {
                    "token": token,
                    "nim": nim,
                    "waktu_mulai": now.isoformat(timespec="seconds"),
                    "batas_waktu": batas_dt.isoformat(timespec="seconds"),
                    "jawaban_json": "{}",
                    "ragu_json": "{}",
                    "pelanggaran": 0,
                    "status": "AKTIF",
                }
                sesi_map[kunci_sesi] = sesi_aktif
                cbt_ai.simpan_sesi_ujian(sesi_map)
                sisa_detik = ujian["durasi_menit"] * 60
                jawaban_saved = {}
                ragu_saved = {}
                pelanggaran = 0

            self._send_json(HTTPStatus.OK, {
                "ujian": ujian,
                "soal": [_strip_kunci_soal(s) for s in soal_ujian],
                "waktu_mulai": sesi_aktif["waktu_mulai"],
                "batas_waktu": sesi_aktif["batas_waktu"],
                "sisa_detik": sisa_detik,
                "jawaban": jawaban_saved,
                "ragu": ragu_saved,
                "pelanggaran": pelanggaran,
            })
            return

        if path == "/api/ujian/autosave":
            sesi = self._require_role("mahasiswa")
            if not sesi:
                return
            nim = sesi["user_id"]
            token = str(data.get("token", "")).strip().upper()
            sesi_map = cbt_ai.muat_sesi_ujian()
            sesi_aktif = sesi_map.get((token, nim))
            if not sesi_aktif or sesi_aktif.get("status") != "AKTIF":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Sesi ujian aktif tidak ditemukan."})
                return

            now = datetime.now()
            try:
                batas_dt = datetime.fromisoformat(sesi_aktif["batas_waktu"])
            except ValueError:
                batas_dt = now
            sisa_detik = max(0, int((batas_dt - now).total_seconds()))

            if "jawaban" in data and isinstance(data["jawaban"], dict):
                sesi_aktif["jawaban_json"] = json.dumps(data["jawaban"], ensure_ascii=False)
            if "ragu" in data and isinstance(data["ragu"], dict):
                sesi_aktif["ragu_json"] = json.dumps(data["ragu"], ensure_ascii=False)
            if "pelanggaran" in data:
                try:
                    sesi_aktif["pelanggaran"] = max(int(sesi_aktif["pelanggaran"]), int(data["pelanggaran"]))
                except (TypeError, ValueError):
                    pass
            cbt_ai.simpan_sesi_ujian(sesi_map)
            self._send_json(HTTPStatus.OK, {
                "sisa_detik": sisa_detik,
                "expired": sisa_detik <= 0,
            })
            return

        if path == "/api/ujian/submit":
            sesi = self._require_role("mahasiswa")
            if not sesi:
                return
            nim = sesi["user_id"]
            token = str(data.get("token", "")).strip().upper()
            jawaban_map = data.get("jawaban", {})

            if not TOKEN_PATTERN.fullmatch(token):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Token harus terdiri dari 6 sampai 10 huruf atau angka."})
                return
            daftar_bayar = cbt_ai.muat_pembayaran()
            if not cbt_ai.cek_status_lunas(daftar_bayar, nim):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Pembayaran mahasiswa belum LUNAS."})
                return

            daftar_rekap = cbt_ai.muat_rekap_nilai()
            if any(r["token"] == token and r["nim"] == nim for r in daftar_rekap):
                self._send_json(HTTPStatus.CONFLICT, {"error": "Mahasiswa sudah menyelesaikan ujian dengan token ini."})
                return

            daftar_ujian = cbt_ai.muat_ujian()
            bank_soal = cbt_ai.muat_bank_soal()
            soal_ujian, _, err_status, err_msg = _pilih_soal_ujian(token, daftar_ujian, bank_soal)
            if err_status is not None:
                self._send_json(err_status, {"error": err_msg})
                return
            if not soal_ujian:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Bank soal ujian masih kosong."})
                return

            poin_pg = 0
            total_bobot = 0
            ada_esai = False
            daftar_esai = cbt_ai.muat_jawaban_esai()

            for soal in soal_ujian:
                bobot = soal.get("bobot", 10)
                total_bobot += bobot
                jawab = str(jawaban_map.get(str(soal["id_soal"]), "")).strip()
                if soal["jenis"] == "PG":
                    if jawab.upper() == soal["kunci"].upper():
                        poin_pg += bobot
                else:
                    ada_esai = True
                    daftar_esai.append({
                        "token": token,
                        "nim": nim,
                        "id_soal": soal["id_soal"],
                        "jawaban": jawab,
                        "bobot": bobot,
                        "skor": None,
                        "catatan": "",
                    })

            nilai_akhir = round((poin_pg / total_bobot * 100), 2) if total_bobot > 0 else 0.0
            nilai_akhir = min(100.0, nilai_akhir)
            rekap_baru = {
                "token": token,
                "nim": nim,
                "nama": daftar_bayar[nim]["nama"],
                "poin_pg": poin_pg,
                "poin_esai": 0,
                "total_bobot": total_bobot,
                "nilai_akhir": nilai_akhir,
                "predikat": cbt_ai.hitung_predikat(nilai_akhir),
                "status_nilai": "MENUNGGU_KOREKSI" if ada_esai else "FINAL",
                "waktu_selesai": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            if ada_esai:
                cbt_ai.simpan_jawaban_esai(daftar_esai)
            daftar_rekap.append(rekap_baru)
            cbt_ai.simpan_rekap_nilai(daftar_rekap)

            sesi_map = cbt_ai.muat_sesi_ujian()
            sesi_aktif = sesi_map.get((token, nim))
            if sesi_aktif:
                sesi_aktif["jawaban_json"] = json.dumps(jawaban_map, ensure_ascii=False)
                sesi_aktif["status"] = "SELESAI"
                cbt_ai.simpan_sesi_ujian(sesi_map)

            self._send_json(HTTPStatus.OK, {"rekap": rekap_baru, "state": _kumpulkan_state(sesi)})
            return

        if path == "/api/esai/nilai":
            sesi = self._require_role("dosen", "admin")
            if not sesi:
                return
            token = str(data.get("token", "")).strip().upper()
            nim = str(data.get("nim", "")).strip()
            try:
                id_soal = int(data.get("id_soal"))
                skor = float(data.get("skor", 0))
            except (TypeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "ID soal atau skor tidak valid."})
                return
            catatan = str(data.get("catatan", "")).strip()

            bank_soal = {s["id_soal"]: s for s in cbt_ai.muat_bank_soal()}
            soal = bank_soal.get(id_soal)
            daftar_esai = cbt_ai.muat_jawaban_esai()
            item_esai = next(
                (
                    item for item in daftar_esai
                    if item["token"] == token and item["nim"] == nim and item["id_soal"] == id_soal
                ),
                None,
            )
            bobot_maks = float(item_esai["bobot"]) if item_esai and item_esai.get("bobot") is not None else (
                float(soal["bobot"]) if soal else 100.0
            )
            if sesi["role"] == "dosen" and soal and soal["id_dosen"].upper() != sesi["user_id"]:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Bukan soal milik dosen ini."})
                return
            if skor < 0 or skor > bobot_maks:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": f"Skor esai harus berada di antara 0 dan {int(bobot_maks) if bobot_maks.is_integer() else bobot_maks}."},
                )
                return

            daftar_rekap = cbt_ai.muat_rekap_nilai()
            ditemukan = False
            for item in daftar_esai:
                if item["token"] == token and item["nim"] == nim and item["id_soal"] == id_soal:
                    item["skor"] = skor
                    item["catatan"] = catatan
                    ditemukan = True
                    break

            if not ditemukan:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Jawaban esai tidak ditemukan."})
                return

            cbt_ai.perbarui_rekap_dari_esai(daftar_rekap, daftar_esai, token, nim)
            cbt_ai.simpan_jawaban_esai(daftar_esai)
            cbt_ai.simpan_rekap_nilai(daftar_rekap)
            self._send_json(HTTPStatus.OK, {"state": _kumpulkan_state(sesi)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint tidak ditemukan."})

    def do_PUT(self):
        """Menangani pembaruan soal melalui endpoint PUT."""
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/soal/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint tidak ditemukan."})
            return

        sesi = self._require_role("dosen", "admin")
        if not sesi:
            return

        try:
            id_soal = int(parsed.path.rsplit("/", 1)[-1])
            data = self._read_json()
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Data atau ID soal tidak valid."})
            return

        bank_soal = cbt_ai.muat_bank_soal()
        id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "")).strip().upper()
        for soal in bank_soal:
            if soal["id_soal"] == id_soal:
                if id_dosen and soal["id_dosen"].upper() != id_dosen:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Bukan soal milik dosen ini."})
                    return
                bobot = _bobot_valid(data, soal.get("bobot", 10))
                if bobot is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Bobot harus berupa bilangan bulat 1 sampai 100."})
                    return
                if str(data.get("pertanyaan", "")).strip():
                    soal["pertanyaan"] = str(data["pertanyaan"]).strip()
                if soal["jenis"] == "PG":
                    opsi_raw = data.get("opsi", {})
                    for h in ("A", "B", "C", "D"):
                        if h in opsi_raw:
                            nilai_opsi = str(opsi_raw[h]).strip()
                            if not nilai_opsi:
                                self._send_json(
                                    HTTPStatus.BAD_REQUEST,
                                    {"error": f"Opsi {h} pada soal pilihan ganda tidak boleh kosong."},
                                )
                                return
                            soal["opsi"][h] = nilai_opsi
                    kunci = str(data.get("kunci", "")).strip().upper()
                    if kunci in ("A", "B", "C", "D"):
                        soal["kunci"] = kunci
                else:
                    if "kunci" in data:
                        soal["kunci"] = str(data["kunci"]).strip()
                soal["bobot"] = bobot
                cbt_ai.simpan_bank_soal(bank_soal)
                self._send_json(HTTPStatus.OK, {"state": _kumpulkan_state(sesi)})
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Soal tidak ditemukan."})

    def do_PATCH(self):
        """Menangani perubahan status atau pengaturan ujian melalui PATCH."""
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/ujian/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint tidak ditemukan."})
            return

        sesi = self._require_role("dosen", "admin")
        if not sesi:
            return

        token = unquote(parsed.path.rsplit("/", 1)[-1]).strip().upper()
        try:
            data = self._read_json()
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Payload JSON tidak valid."})
            return
        id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "")).strip().upper()

        daftar_ujian = cbt_ai.muat_ujian()
        if token not in daftar_ujian:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Ujian tidak ditemukan."})
            return
        if id_dosen and daftar_ujian[token]["id_dosen"] != id_dosen:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Bukan ujian milik dosen ini."})
            return

        aksi = str(data.get("action", "toggle_status")).strip().lower()
        if aksi == "toggle_review":
            daftar_ujian[token]["boleh_review"] = not bool(daftar_ujian[token].get("boleh_review"))
        else:
            status_baru = "NONAKTIF" if daftar_ujian[token]["status"] == "AKTIF" else "AKTIF"
            daftar_ujian[token]["status"] = status_baru
        cbt_ai.simpan_ujian(daftar_ujian)
        self._send_json(HTTPStatus.OK, {"state": _kumpulkan_state(sesi)})

    def do_DELETE(self):
        """Menangani penghapusan akun mahasiswa dan soal melalui endpoint DELETE."""
        parsed = urlparse(self.path)
        student_prefix = "/api/admin/mahasiswa/"
        if parsed.path.startswith(student_prefix):
            sesi = self._require_role("admin")
            if not sesi:
                return

            nim = unquote(parsed.path[len(student_prefix):])
            if not re.fullmatch(r"[0-9]{1,32}", nim):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "NIM akun yang akan dihapus tidak valid."})
                return

            try:
                pembayaran_lama = cbt_ai.muat_pembayaran()
                pin_lama = cbt_ai.muat_pin_mahasiswa()
                sesi_lama = cbt_ai.muat_sesi_ujian()
                esai_lama = cbt_ai.muat_jawaban_esai()
                rekap_lama = cbt_ai.muat_rekap_nilai()
            except (OSError, RuntimeError, ValueError):
                LOGGER.exception("Gagal memuat seluruh data sebelum menghapus akun mahasiswa %s.", nim)
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "Data akun mahasiswa gagal dimuat. Belum ada data yang dihapus."},
                )
                return

            if nim not in pembayaran_lama:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Akun mahasiswa tidak ditemukan."})
                return

            pembayaran_baru = dict(pembayaran_lama)
            pembayaran_baru.pop(nim)
            pin_baru = dict(pin_lama)
            pin_baru.pop(nim, None)
            sesi_baru = {
                key: value for key, value in sesi_lama.items()
                if value.get("nim") != nim
            }
            esai_baru = [item for item in esai_lama if item["nim"] != nim]
            rekap_baru = [item for item in rekap_lama if item["nim"] != nim]

            saves = [
                (lambda: cbt_ai.simpan_pembayaran(pembayaran_baru),
                 lambda: cbt_ai.simpan_pembayaran(pembayaran_lama)),
                (lambda: cbt_ai.simpan_pin_mahasiswa(pin_baru),
                 lambda: cbt_ai.simpan_pin_mahasiswa(pin_lama)),
                (lambda: cbt_ai.simpan_sesi_ujian(sesi_baru),
                 lambda: cbt_ai.simpan_sesi_ujian(sesi_lama)),
                (lambda: cbt_ai.simpan_jawaban_esai(esai_baru),
                 lambda: cbt_ai.simpan_jawaban_esai(esai_lama)),
                (lambda: cbt_ai.simpan_rekap_nilai(rekap_baru),
                 lambda: cbt_ai.simpan_rekap_nilai(rekap_lama)),
            ]
            try:
                for save, _restore in saves:
                    save()
            except (OSError, RuntimeError, ValueError):
                LOGGER.exception("Gagal menyimpan penghapusan akun mahasiswa %s; memulihkan data.", nim)
                restore_failed = False
                for _save, restore in saves:
                    try:
                        restore()
                    except (OSError, RuntimeError, ValueError):
                        restore_failed = True
                        LOGGER.exception("Gagal memulihkan data saat penghapusan akun mahasiswa %s.", nim)
                message = (
                    "Penghapusan gagal dan pemulihan data tidak tuntas. Segera periksa penyimpanan."
                    if restore_failed
                    else "Penghapusan gagal; data mahasiswa sebelumnya telah dipulihkan."
                )
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": message})
                return

            with _SESSION_LOCK:
                revoked_tokens = [
                    token for token, active_session in SESSIONS.items()
                    if active_session["role"] == "mahasiswa" and active_session["user_id"] == nim
                ]
                for token in revoked_tokens:
                    SESSIONS.pop(token, None)

            try:
                state = _kumpulkan_state(sesi)
            except (OSError, RuntimeError, ValueError):
                LOGGER.exception("Akun mahasiswa %s terhapus, tetapi state dashboard gagal dimuat.", nim)
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "Akun mahasiswa telah dihapus, tetapi daftar terbaru gagal dimuat. Muat ulang dashboard."},
                )
                return
            self._send_json(HTTPStatus.OK, {"state": state})
            return

        if not parsed.path.startswith("/api/soal/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint tidak ditemukan."})
            return

        sesi = self._require_role("dosen", "admin")
        if not sesi:
            return

        try:
            id_soal = int(parsed.path.rsplit("/", 1)[-1])
            data = self._read_json()
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Permintaan hapus tidak valid."})
            return

        id_dosen = sesi["user_id"] if sesi["role"] == "dosen" else str(data.get("id_dosen", "")).strip().upper()
        bank_soal = cbt_ai.muat_bank_soal()
        for idx, soal in enumerate(bank_soal):
            if soal["id_soal"] == id_soal:
                if id_dosen and soal["id_dosen"].upper() != id_dosen:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Bukan soal milik dosen ini."})
                    return
                bank_soal.pop(idx)
                cbt_ai.simpan_bank_soal(bank_soal)
                self._send_json(HTTPStatus.OK, {"state": _kumpulkan_state(sesi)})
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Soal tidak ditemukan."})


def jalankan_server(host="127.0.0.1", port=8000):
    """Menjalankan server web CBT-AI pada alamat dan port tertentu."""
    server = ThreadingHTTPServer((host, port), CBTRequestHandler)
    print(f"Server CBT-AI Web berjalan di http://{host}:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        server.server_close()


if __name__ == "__main__":
    jalankan_server()
