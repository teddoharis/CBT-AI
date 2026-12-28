import json
import os
import shutil
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.client import HTTPConnection
from http.server import HTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import cbt_ai
import web_server
from web_server import SESSIONS, CBTRequestHandler


class F1F3WebApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Menyalakan satu server HTTP uji untuk seluruh metode tes."""
        cls.server = HTTPServer(("127.0.0.1", 0), CBTRequestHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        """Menghentikan server HTTP uji setelah seluruh tes selesai."""
        cls.server.shutdown()
        cls.server.server_close()
        cls.server_thread.join()

    def setUp(self):
        """Menyiapkan direktori data terisolasi, sesi kosong, dan akun dosen uji."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_cwd = os.getcwd()
        self.previous_base_dir = cbt_ai.BASE_DIR
        os.chdir(self.temp_dir.name)
        cbt_ai.BASE_DIR = self.temp_dir.name
        SESSIONS.clear()
        cbt_ai.simpan_akun_dosen({
            "D01": {"id_dosen": "D01", "nama": "Bu Desi", "pin": "4821"},
            "D02": {"id_dosen": "D02", "nama": "Pak Dadang", "pin": "7390"},
        })

    def tearDown(self):
        """Memulihkan direktori kerja dan data global setelah setiap tes."""
        os.chdir(self.previous_cwd)
        cbt_ai.BASE_DIR = self.previous_base_dir
        SESSIONS.clear()
        self.temp_dir.cleanup()

    def post(self, path, payload, token=None):
        """Mengirim permintaan POST JSON dan mengembalikan status serta respons."""
        return self.request("POST", path, payload, token=token)

    def post_raw(self, path, body, content_length=None):
        """Mengirim body POST mentah untuk menguji penanganan payload tidak valid."""
        return self.request_raw("POST", path, body, content_length=content_length)

    def request_raw(self, method, path, body, content_length=None, token=None):
        """Mengirim request dengan body mentah, panjang opsional, dan token sesi."""
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {"Content-Type": "application/json"}
        if content_length is not None:
            headers["Content-Length"] = str(content_length)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            try:
                return response.status, json.loads(response.read().decode("utf-8"))
            finally:
                response.close()
        finally:
            connection.close()

    def get(self, path, token=None):
        """Mengirim permintaan GET dan mengembalikan status serta respons JSON."""
        return self.request("GET", path, None, token=token)

    def request(self, method, path, payload=None, token=None):
        """Mengirim permintaan HTTP uji dengan payload dan token opsional."""
        headers = {}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            response = urlopen(request)
            try:
                return response.status, json.loads(response.read().decode("utf-8"))
            finally:
                response.close()
        except HTTPError as error:
            try:
                return error.code, json.loads(error.read().decode("utf-8"))
            finally:
                error.close()

    def login_admin(self, pin="1234"):
        """Masuk sebagai Admin dan mengembalikan token sesi hasil login."""
        status, res = self.post("/api/admin/login", {"id_admin": "ADMIN", "pin": pin})
        self.assertEqual(status, 200)
        return res["token"]

    def login_dosen(self, id_dosen="D01", pin="4821"):
        """Masuk sebagai dosen uji dan mengembalikan token sesinya."""
        status, res = self.post("/api/dosen/login", {"id_dosen": id_dosen, "pin": pin})
        self.assertEqual(status, 200)
        return res["token"]

    def login_mahasiswa(self, nim, pin=None):
        """Masuk sebagai mahasiswa uji dengan PIN yang diberikan atau PIN awal."""
        status, res = self.post("/api/mahasiswa/login", {"nim": nim, "pin": pin or nim[::-1]})
        self.assertEqual(status, 200)
        return res["token"]

    def test_sample_question_import_is_integrated_and_idempotent(self):
        """Memastikan soal contoh terintegrasi dan impor berulang tidak menggandakan soal."""
        bank_soal = []

        self.assertEqual(cbt_ai.impor_soal_contoh(bank_soal, "D01"), 4)
        self.assertEqual(cbt_ai.impor_soal_contoh(bank_soal, "D01"), 0)
        self.assertEqual(len(bank_soal), 4)
        self.assertTrue(all(soal["id_dosen"] == "D01" for soal in bank_soal))

    def test_sample_question_import_api_uses_integrated_data(self):
        """Memastikan endpoint impor soal memakai sumber data contoh terintegrasi."""
        dosen_token = self.login_dosen()

        status, response = self.post(
            "/api/soal/impor-contoh", {}, token=dosen_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(response["imported"], 4)

        status, response = self.post(
            "/api/soal/impor-contoh", {}, token=dosen_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(response["imported"], 0)

    def test_csv_question_import_api(self):
        """Memastikan dosen dapat mengunggah soal dari isi file CSV."""
        dosen_token = self.login_dosen()
        csv_text = (
            "jenis,pertanyaan,kunci,bobot\n"
            "ESAI,Jelaskan fotosintesis?,Ringkasan proses cahaya,20\n"
        )

        status, response = self.post(
            "/api/soal/import-csv",
            {"csv_text": csv_text},
            token=dosen_token,
        )

        self.assertEqual(status, 200)
        self.assertEqual(response["imported"], 1)
        self.assertEqual(response["skipped"], [])

    def test_practice_tokens_are_integrated_without_token_folder(self):
        """Memastikan token latihan tersedia tanpa direktori token terpisah."""
        self.assertEqual(
            cbt_ai.muat_token_valid(),
            ["CBT2026A", "CBT2026B"],
        )

    def test_admin_login_requires_id_and_pin(self):
        """Memastikan login Admin memerlukan ID yang benar dan PIN yang valid."""
        wrong_id_status, _ = self.post(
            "/api/admin/login",
            {"id_admin": "ADMIN-OTHER", "pin": "1234"},
        )
        self.assertEqual(wrong_id_status, 401)

        missing_id_status, _ = self.post("/api/admin/login", {"pin": "1234"})
        self.assertEqual(missing_id_status, 401)

        lowercase_id_status, _ = self.post(
            "/api/admin/login",
            {"id_admin": "admin", "pin": "1234"},
        )
        self.assertEqual(lowercase_id_status, 200)

        admin_token = self.login_admin()
        self.assertTrue(admin_token)

    def test_malformed_post_bodies_return_bad_request(self):
        """Memastikan JSON rusak, UTF-8 invalid, payload non-object, dan panjang invalid ditolak."""
        for body in (b"{", b"\xff", b"[]"):
            with self.subTest(body=body):
                status, response = self.post_raw("/api/admin/login", body)
                self.assertEqual(status, 400)
                self.assertIn("error", response)

        status, response = self.post_raw(
            "/api/admin/login",
            b"",
            content_length="bukan-angka",
        )
        self.assertEqual(status, 400)
        self.assertIn("error", response)

        negative_length_status, _ = self.post_raw(
            "/api/admin/login",
            b"",
            content_length="-1",
        )
        self.assertEqual(negative_length_status, 400)

        admin_token = self.login_admin()
        put_status, _ = self.request_raw(
            "PUT",
            "/api/soal/1",
            b"{",
            token=admin_token,
        )
        self.assertEqual(put_status, 400)
        patch_status, _ = self.request_raw(
            "PATCH",
            "/api/ujian/TEST01",
            b"{",
            token=admin_token,
        )
        self.assertEqual(patch_status, 400)

    def test_token_format_and_question_weight_bounds(self):
        """Memastikan validasi token ujian dan rentang bobot berlaku di API."""
        # Unauthenticated write is rejected (#1)
        unauth_status, _ = self.post(
            "/api/ujian",
            {"token": "TEST01", "id_dosen": "D01", "nama_ujian": "Ujian"},
        )
        self.assertEqual(unauth_status, 401)

        dosen_token = self.login_dosen("D01", "4821")

        # Duration 0 is rejected instead of coerced to 30 (#11)
        zero_dur_status, _ = self.post(
            "/api/ujian",
            {"token": "TEST00", "nama_ujian": "Ujian", "durasi_menit": 0},
            token=dosen_token,
        )
        self.assertEqual(zero_dur_status, 400)

        invalid_token_status, _ = self.post(
            "/api/ujian",
            {"token": "SHORT", "nama_ujian": "Ujian"},
            token=dosen_token,
        )
        self.assertEqual(invalid_token_status, 400)
        valid_token_status, _ = self.post(
            "/api/ujian",
            {"token": "TEST01", "nama_ujian": "Ujian", "durasi_menit": 45},
            token=dosen_token,
        )
        self.assertEqual(valid_token_status, 201)

        payload = {
            "jenis": "PG",
            "pertanyaan": "Pertanyaan tes",
            "opsi": {"A": "a", "B": "b", "C": "c", "D": "d"},
            "kunci": "A",
            "bobot": 101,
        }
        invalid_weight_status, _ = self.post("/api/soal", payload, token=dosen_token)
        self.assertEqual(invalid_weight_status, 400)

        payload["bobot"] = 100
        valid_weight_status, result = self.post("/api/soal", payload, token=dosen_token)
        self.assertEqual(valid_weight_status, 201)
        self.assertEqual(result["soal"]["bobot"], 100)

        payload["pertanyaan"] = "Pertanyaan diperbarui"
        payload["bobot"] = 0
        invalid_update_status, _ = self.request(
            "PUT",
            f"/api/soal/{result['soal']['id_soal']}",
            payload,
            token=dosen_token,
        )
        self.assertEqual(invalid_update_status, 400)

    def test_new_payment_requires_ten_digit_nim_and_rejected_proof_can_be_resubmitted(self):
        """Memastikan tagihan valid, penolakan beralasan, dan pengajuan ulang mahasiswa."""
        admin_token = self.login_admin()

        invalid_nim_status, _ = self.post(
            "/api/pembayaran",
            {"nim": "6726", "nama": "Mahasiswa Lama", "nominal": "50000"},
            token=admin_token,
        )
        self.assertEqual(invalid_nim_status, 400)

        missing_instructions_status, _ = self.post(
            "/api/pembayaran",
            {
                "nim": "6725301098",
                "nama": "Mahasiswa Tanpa Instruksi",
                "nominal": "50000",
            },
            token=admin_token,
        )
        self.assertEqual(missing_instructions_status, 400)

        nim = "6725301099"
        created_status, _ = self.post(
            "/api/pembayaran",
            {
                "nim": nim,
                "nama": "Mahasiswa Tes",
                "nominal": "50000",
                "instruksi_pembayaran": "Transfer ke rekening uji lalu simpan referensinya.",
            },
            token=admin_token,
        )
        self.assertEqual(created_status, 201)

        mhs_token = self.login_mahasiswa(nim)
        _, student_state = self.get("/api/state", token=mhs_token)
        self.assertEqual(
            student_state["pembayaran"][0]["instruksi_pembayaran"],
            "Transfer ke rekening uji lalu simpan referensinya.",
        )
        approved_before_submission, _ = self.post(
            "/api/pembayaran/konfirmasi",
            {"nim": nim},
            token=admin_token,
        )
        self.assertEqual(approved_before_submission, 409)

        submitted_status, submitted = self.post(
            "/api/pembayaran/bukti",
            {"kode_bukti": "TRX-TEST-1"},
            token=mhs_token,
        )
        self.assertEqual(submitted_status, 200)
        self.assertEqual(submitted["state"]["pembayaran"][0]["status"], "MENUNGGU")
        self.assertTrue(submitted["state"]["pembayaran"][0]["waktu_pengajuan"])

        duplicate_submission, _ = self.post(
            "/api/pembayaran/bukti",
            {"kode_bukti": "TRX-TEST-DUPLICATE"},
            token=mhs_token,
        )
        self.assertEqual(duplicate_submission, 409)

        rejection_without_reason, _ = self.post(
            "/api/pembayaran/keputusan",
            {"nim": nim, "status": "DITOLAK"},
            token=admin_token,
        )
        self.assertEqual(rejection_without_reason, 400)

        rejected_status, rejected = self.post(
            "/api/pembayaran/keputusan",
            {"nim": nim, "status": "DITOLAK", "alasan_tolak": "Nominal transfer kurang"},
            token=admin_token,
        )
        self.assertEqual(rejected_status, 200)
        rejected_payment = next(item for item in rejected["state"]["pembayaran"] if item["nim"] == nim)
        self.assertEqual(rejected_payment["status"], "DITOLAK")
        self.assertEqual(rejected_payment["alasan_tolak"], "Nominal transfer kurang")
        self.assertTrue(rejected_payment["waktu_pengajuan"])
        self.assertTrue(rejected_payment["waktu_konfirmasi"])

        resubmitted_status, resubmitted = self.post(
            "/api/pembayaran/bukti",
            {"kode_bukti": "TRX-TEST-2"},
            token=mhs_token,
        )
        self.assertEqual(resubmitted_status, 200)
        resubmitted_payment = resubmitted["state"]["pembayaran"][0]
        self.assertEqual(resubmitted_payment["status"], "MENUNGGU")
        self.assertEqual(resubmitted_payment["kode_bukti"], "TRX-TEST-2")
        self.assertEqual(resubmitted_payment["alasan_tolak"], "")

        approved_status, approved = self.post(
            "/api/pembayaran/konfirmasi",
            {"nim": nim},
            token=admin_token,
        )
        self.assertEqual(approved_status, 200)
        approved_payment = next(item for item in approved["state"]["pembayaran"] if item["nim"] == nim)
        self.assertEqual(approved_payment["status"], "LUNAS")
        self.assertEqual(approved_payment["kode_bukti"], "TRX-TEST-2")
        self.assertTrue(approved_payment["waktu_pengajuan"])
        self.assertTrue(approved_payment["waktu_konfirmasi"])

    def test_payment_amount_must_be_positive_and_admin_can_edit_or_cancel_safe_invoices(self):
        """Memastikan nominal positif dan pembatasan ubah/batal tagihan lewat API."""
        admin_token = self.login_admin()
        nim = "6725301097"
        base_payment = {
            "nim": nim,
            "nama": "Mahasiswa Tagihan",
            "nominal": "0",
            "instruksi_pembayaran": "Transfer ke rekening uji.",
        }

        zero_status, _ = self.post("/api/pembayaran", base_payment, token=admin_token)
        self.assertEqual(zero_status, 400)
        negative_payment = {**base_payment, "nominal": "-1"}
        negative_status, _ = self.post("/api/pembayaran", negative_payment, token=admin_token)
        self.assertEqual(negative_status, 400)

        valid_payment = {**base_payment, "nominal": "50000"}
        created_status, _ = self.post("/api/pembayaran", valid_payment, token=admin_token)
        self.assertEqual(created_status, 201)

        edited_status, edited = self.post(
            "/api/pembayaran/ubah",
            {
                **valid_payment,
                "nama": "Nama Diperbarui",
                "nominal": "75000",
                "instruksi_pembayaran": "Transfer Rp75.000 ke rekening uji.",
            },
            token=admin_token,
        )
        self.assertEqual(edited_status, 200)
        edited_payment = edited["state"]["pembayaran"][0]
        self.assertEqual(edited_payment["nama"], "Nama Diperbarui")
        self.assertEqual(edited_payment["nominal"], "75000")
        self.assertEqual(edited_payment["status"], "BELUM")

        mhs_token = self.login_mahasiswa(nim)
        submitted_status, _ = self.post(
            "/api/pembayaran/bukti",
            {"kode_bukti": "TRX-EDIT-TEST"},
            token=mhs_token,
        )
        self.assertEqual(submitted_status, 200)
        canceled_pending_status, _ = self.post(
            "/api/pembayaran/batal",
            {"nim": nim},
            token=admin_token,
        )
        self.assertEqual(canceled_pending_status, 409)
        edited_pending_status, _ = self.post(
            "/api/pembayaran/ubah",
            {
                **valid_payment,
                "nominal": "90000",
            },
            token=admin_token,
        )
        self.assertEqual(edited_pending_status, 409)

        cancellable_nim = "6725301096"
        created_cancel_status, _ = self.post(
            "/api/pembayaran",
            {**valid_payment, "nim": cancellable_nim},
            token=admin_token,
        )
        self.assertEqual(created_cancel_status, 201)
        canceled_status, canceled = self.post(
            "/api/pembayaran/batal",
            {"nim": cancellable_nim},
            token=admin_token,
        )
        self.assertEqual(canceled_status, 200)
        self.assertNotIn(cancellable_nim, [item["nim"] for item in canceled["state"]["pembayaran"]])

    def test_payment_api_returns_server_error_when_storage_fails(self):
        """Memastikan kegagalan penyimpanan pembayaran menghasilkan respons HTTP 500."""
        admin_token = self.login_admin()
        with patch.object(
            cbt_ai,
            "simpan_pembayaran",
            side_effect=RuntimeError("storage gagal"),
        ):
            with self.assertLogs("web_server", level="ERROR"):
                status, response = self.post(
                    "/api/pembayaran",
                    {
                        "nim": "6725301095",
                        "nama": "Mahasiswa Uji",
                        "nominal": "50000",
                        "instruksi_pembayaran": "Transfer ke rekening uji.",
                    },
                    token=admin_token,
                )

        self.assertEqual(status, 500)
        self.assertEqual(response["error"], "Data pembayaran gagal disimpan.")

    def test_payment_api_returns_server_error_when_storage_read_fails(self):
        """Memastikan kegagalan membaca data pembayaran menghasilkan respons HTTP 500."""
        admin_token = self.login_admin()
        with patch.object(
            cbt_ai,
            "muat_pembayaran",
            side_effect=RuntimeError("storage tidak tersedia"),
        ):
            with self.assertLogs("web_server", level="ERROR"):
                status, response = self.post(
                    "/api/pembayaran",
                    {
                        "nim": "6725301094",
                        "nama": "Mahasiswa Uji",
                        "nominal": "50000",
                        "instruksi_pembayaran": "Transfer ke rekening uji.",
                    },
                    token=admin_token,
                )

        self.assertEqual(status, 500)
        self.assertEqual(response["error"], "Data pembayaran gagal dimuat.")

    def test_static_files_cannot_escape_web_directory(self):
        """Memastikan path traversal tidak dapat membaca berkas di luar folder web."""
        previous_web_dir = web_server.WEB_DIR
        temp_root = tempfile.mkdtemp()
        web_root = os.path.join(temp_root, "web")
        sibling_root = os.path.join(temp_root, "web_backup")
        os.makedirs(web_root)
        os.makedirs(sibling_root)
        with open(os.path.join(sibling_root, "private.txt"), "w", encoding="utf-8") as file:
            file.write("private")
        web_server.WEB_DIR = web_root
        try:
            request = Request(f"{self.base_url}/%2e%2e/web_backup/private.txt")
            with self.assertRaises(HTTPError) as error_context:
                urlopen(request)
            self.assertEqual(error_context.exception.code, 404)
            error_context.exception.close()
        finally:
            web_server.WEB_DIR = previous_web_dir
            shutil.rmtree(temp_root)

    def test_hashed_pins_role_filtered_state_schedule_autosave_and_review(self):
        """Memastikan hash PIN, pemfilteran peran, jadwal, autosave, dan review ujian."""
        admin_token = self.login_admin("1234")
        # Admin PIN change (#2)
        chg_pin_st, _ = self.post(
            "/api/admin/pin",
            {"current_pin": "1234", "new_pin": "9876"},
            token=admin_token,
        )
        self.assertEqual(chg_pin_st, 200)
        bad_admin_st, _ = self.post(
            "/api/admin/login",
            {"id_admin": "ADMIN", "pin": "1234"},
        )
        self.assertEqual(bad_admin_st, 401)
        admin_token = self.login_admin("9876")

        # Dosen PIN auto-upgraded to pbkdf2$ on login & new dosen hashed (#2)
        dosen_token = self.login_dosen("D01", "4821")
        dosen_map = cbt_ai.muat_akun_dosen()
        self.assertTrue(dosen_map["D01"]["pin"].startswith("pbkdf2$"))

        # Create PG & Esai questions
        _, s_pg = self.post(
            "/api/soal",
            {
                "jenis": "PG",
                "pertanyaan": "2+2?",
                "opsi": {"A": "3", "B": "4", "C": "5", "D": "6"},
                "kunci": "B",
                "bobot": 40,
            },
            token=dosen_token,
        )
        _, s_esai = self.post(
            "/api/soal",
            {
                "jenis": "ESAI",
                "pertanyaan": "Apa itu fungsi?",
                "kunci": "blok kode reusable",
                "bobot": 60,
            },
            token=dosen_token,
        )
        id_pg = s_pg["soal"]["id_soal"]
        id_esai = s_esai["soal"]["id_soal"]

        # Create scheduled exam (future start -> blocked) (#6)
        future_start = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        future_end = (datetime.now() + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M")
        self.post(
            "/api/ujian",
            {
                "token": "FUTR01",
                "nama_ujian": "Ujian Masa Depan",
                "durasi_menit": 30,
                "waktu_mulai": future_start,
                "waktu_selesai": future_end,
                "boleh_review": False,
            },
            token=dosen_token,
        )

        # Create active exam with review enabled (#6, #7)
        past_start = (datetime.now() - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
        self.post(
            "/api/ujian",
            {
                "token": "AKTIF1",
                "nama_ujian": "Ujian Aktif",
                "durasi_menit": 25,
                "waktu_mulai": past_start,
                "waktu_selesai": future_end,
                "boleh_review": True,
            },
            token=dosen_token,
        )

        # Setup student & confirm payment
        nim = "6725301088"
        self.post(
            "/api/pembayaran",
            {
                "nim": nim,
                "nama": "Siswa Uji",
                "nominal": 50000,
                "instruksi_pembayaran": "Transfer ke rekening uji.",
            },
            token=admin_token,
        )
        self.post(
            "/api/pembayaran/bukti",
            {"kode_bukti": "TRX-88"},
            token=self.login_mahasiswa(nim),
        )
        self.post("/api/pembayaran/konfirmasi", {"nim": nim}, token=admin_token)
        mhs_token = self.login_mahasiswa(nim)

        # Role-filtered /api/state (#4)
        _, pub_state = self.get("/api/state")
        self.assertEqual(pub_state["bank_soal"], [])
        self.assertEqual(pub_state["pembayaran"], [])
        _, mhs_state = self.get("/api/state", token=mhs_token)
        self.assertTrue(all("kunci" not in s for s in mhs_state["bank_soal"]))
        self.assertEqual(len(mhs_state["pembayaran"]), 1)

        # Scheduled future exam rejected (#6)
        fut_st, _ = self.post("/api/ujian/mulai", {"token": "FUTR01"}, token=mhs_token)
        self.assertEqual(fut_st, 403)

        # Start exam & autosave (#3)
        start_st, start_res = self.post("/api/ujian/mulai", {"token": "AKTIF1"}, token=mhs_token)
        self.assertEqual(start_st, 200)
        self.assertTrue(all("kunci" not in s for s in start_res["soal"]))
        self.assertGreater(start_res["sisa_detik"], 0)

        save_st, _ = self.post(
            "/api/ujian/autosave",
            {"token": "AKTIF1", "jawaban": {str(id_pg): "B"}, "pelanggaran": 1},
            token=mhs_token,
        )
        self.assertEqual(save_st, 200)

        # Resume restores saved answer
        _, resume_res = self.post("/api/ujian/mulai", {"token": "AKTIF1"}, token=mhs_token)
        self.assertEqual(resume_res["jawaban"][str(id_pg)], "B")
        self.assertEqual(resume_res["pelanggaran"], 1)

        # Submit exam
        sub_st, sub_res = self.post(
            "/api/ujian/submit",
            {"token": "AKTIF1", "jawaban": {str(id_pg): "B", str(id_esai): "blok kode"}},
            token=mhs_token,
        )
        self.assertEqual(sub_st, 200)
        self.assertEqual(sub_res["rekap"]["poin_pg"], 40)

        # Essay grading bounds check (#11)
        oob_st, _ = self.post(
            "/api/esai/nilai",
            {"token": "AKTIF1", "nim": nim, "id_soal": id_esai, "skor": 61, "catatan": "Over"},
            token=dosen_token,
        )
        self.assertEqual(oob_st, 400)

        ok_grade_st, _ = self.post(
            "/api/esai/nilai",
            {"token": "AKTIF1", "nim": nim, "id_soal": id_esai, "skor": 50, "catatan": "Tepat"},
            token=dosen_token,
        )
        self.assertEqual(ok_grade_st, 200)

        # Review exam (#7)
        rev_st, rev_res = self.get("/api/mahasiswa/review?token=AKTIF1", token=mhs_token)
        self.assertEqual(rev_st, 200)
        self.assertEqual(len(rev_res["items"]), 2)
        esai_item = next(x for x in rev_res["items"] if x["id_soal"] == id_esai)
        self.assertEqual(esai_item["skor_esai"], 50.0)
        self.assertEqual(esai_item["catatan_dosen"], "Tepat")

        # Toggle review off -> 403
        self.request("PATCH", "/api/ujian/AKTIF1", {"action": "toggle_review"}, token=dosen_token)
        rev_closed_st, _ = self.get("/api/mahasiswa/review?token=AKTIF1", token=mhs_token)
        self.assertEqual(rev_closed_st, 403)

    def test_portal_navigation_labels_and_mobile_layout_are_present(self):
        """Memastikan label navigasi baru dan aturan bottom navigation tersedia."""
        root = os.path.dirname(os.path.dirname(__file__))
        body_path = os.path.join(root, "web", "body.html")
        css_path = os.path.join(root, "web", "style.css")

        with open(body_path, "r", encoding="utf-8") as body_file:
            body = body_file.read()
        with open(css_path, "r", encoding="utf-8") as css_file:
            css = css_file.read()

        for label in ("Soal", "Ujian", "Koreksi", "Nilai", "Beranda", "Akun", "Bayar", "Dosen", "Pantau"):
            self.assertIn(f"<span>{label}</span>", body)
        self.assertIn('class="nav-icon"', body)
        self.assertIn("@media (max-width: 767px)", css)
        self.assertIn("position: fixed", css)
        self.assertIn("bottom: 0", css)
        self.assertIn(".ujian-aktif .portal-sidebar", css)


if __name__ == "__main__":
    unittest.main()
