import contextlib
import io
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

import cbt_ai


class PaymentFlowTests(unittest.TestCase):
    def setUp(self):
        """Mengisolasi data pembayaran ke direktori sementara untuk satu tes."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_base_dir = cbt_ai.BASE_DIR
        cbt_ai.BASE_DIR = self.temp_dir.name
        self.supabase_patcher = patch.object(
            cbt_ai.supabase_store, "is_configured", return_value=False
        )
        self.supabase_patcher.start()

    def tearDown(self):
        """Memulihkan direktori dasar dan menghapus data sementara tes."""
        self.supabase_patcher.stop()
        cbt_ai.BASE_DIR = self.previous_base_dir
        self.temp_dir.cleanup()

    def add_student(self, nim="1234567890", status="BELUM"):
        """Menyimpan satu tagihan mahasiswa uji dengan status yang ditentukan."""
        cbt_ai.simpan_pembayaran({
            nim: {
                "nim": nim,
                "nama": "Mahasiswa Uji",
                "nominal": "50000",
                "instruksi_pembayaran": "Transfer ke rekening kampus.",
                "kode_bukti": "",
                "status": status,
                "waktu_pengajuan": "",
                "waktu_konfirmasi": "",
                "alasan_tolak": "",
            }
        })

    def test_missing_payment_file_returns_empty_dictionary(self):
        """Memastikan loader pembayaran mengembalikan dictionary kosong tanpa CSV."""
        self.assertEqual(cbt_ai.muat_pembayaran(), {})

    def test_csv_write_errors_are_reported_with_file_context(self):
        """Memastikan kegagalan menulis CSV diteruskan dengan konteks berkas."""
        with patch("builtins.open", side_effect=OSError("disk penuh")):
            with self.assertRaisesRegex(RuntimeError, "Gagal menyimpan pembayaran.csv"):
                cbt_ai._tulis_csv("pembayaran.csv", ["nim"], [])

    def test_registration_reports_payment_storage_failure(self):
        """Memastikan Admin mendapat pesan gagal dan bukan pesan sukses saat simpan gagal."""
        with patch("builtins.input", side_effect=["1234567890", "Mahasiswa Uji", "50000"]):
            with patch.object(cbt_ai, "simpan_pembayaran", side_effect=RuntimeError("storage gagal")):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    berhasil = cbt_ai.daftarkan_peserta()

        self.assertFalse(berhasil)
        self.assertIn("Gagal menyimpan data pembayaran", output.getvalue())
        self.assertNotIn("berhasil ditambahkan", output.getvalue())

    def test_admin_registration_validates_nim_and_saves_initial_billing(self):
        """Memastikan pendaftaran Admin menolak NIM invalid dan menyimpan tagihan BELUM."""
        with patch("builtins.input", side_effect=["12345"]):
            self.assertFalse(cbt_ai.daftarkan_peserta())

        with patch("builtins.input", side_effect=["1234567890", "Mahasiswa Uji", "50000"]):
            self.assertTrue(cbt_ai.daftarkan_peserta())

        payment = cbt_ai.muat_pembayaran()["1234567890"]
        self.assertEqual(payment["nama"], "Mahasiswa Uji")
        self.assertEqual(payment["nominal"], "50000")
        self.assertEqual(payment["status"], "BELUM")

    def test_student_proof_must_be_nonempty_and_records_submission_time(self):
        """Memastikan referensi tidak kosong dan waktu pengajuan tersimpan."""
        self.add_student()

        with patch("builtins.input", return_value="  "):
            self.assertFalse(cbt_ai.konfirmasi_pembayaran("1234567890"))
        self.assertEqual(cbt_ai.muat_pembayaran()["1234567890"]["status"], "BELUM")

        with patch("builtins.input", return_value="TRX-0001"):
            self.assertTrue(cbt_ai.konfirmasi_pembayaran("1234567890"))

        payment = cbt_ai.muat_pembayaran()["1234567890"]
        self.assertEqual(payment["status"], "MENUNGGU")
        self.assertEqual(payment["kode_bukti"], "TRX-0001")
        datetime.strptime(payment["waktu_pengajuan"], "%Y-%m-%d %H:%M:%S")

    def test_admin_can_reject_then_approve_pending_payment(self):
        """Memastikan Admin wajib memberi alasan dan dapat menolak lalu melunasi."""
        self.add_student()
        with patch("builtins.input", return_value="TRX-0001"):
            cbt_ai.konfirmasi_pembayaran("1234567890")

        with patch("builtins.input", side_effect=["1234567890", "DITOLAK", "  "]):
            self.assertFalse(cbt_ai.verifikasi_pembayaran())
        self.assertEqual(cbt_ai.muat_pembayaran()["1234567890"]["status"], "MENUNGGU")

        with patch("builtins.input", side_effect=["1234567890", "DITOLAK", "Bukti buram"]):
            self.assertTrue(cbt_ai.verifikasi_pembayaran())
        rejected = cbt_ai.muat_pembayaran()["1234567890"]
        self.assertEqual(rejected["status"], "DITOLAK")
        self.assertEqual(rejected["alasan_tolak"], "Bukti buram")
        self.assertTrue(rejected["waktu_pengajuan"])
        self.assertTrue(rejected["waktu_konfirmasi"])

        with patch("builtins.input", return_value="TRX-0002"):
            self.assertTrue(cbt_ai.konfirmasi_pembayaran("1234567890"))
        with patch("builtins.input", side_effect=["1234567890", "LUNAS"]):
            self.assertTrue(cbt_ai.verifikasi_pembayaran())
        approved = cbt_ai.muat_pembayaran()["1234567890"]
        self.assertEqual(approved["status"], "LUNAS")
        self.assertEqual(approved["alasan_tolak"], "")
        self.assertTrue(approved["waktu_pengajuan"])
        self.assertTrue(approved["waktu_konfirmasi"])

    def test_exam_eligibility_has_clear_message_for_each_state(self):
        """Memastikan izin ujian memberi hasil dan pesan untuk setiap status pembayaran."""
        payments = {
            "1111111111": {"status": "BELUM"},
            "2222222222": {"status": "MENUNGGU"},
            "3333333333": {"status": "DITOLAK", "alasan_tolak": "Bukti buram"},
            "4444444444": {"status": "LUNAS"},
            "5555555555": {"status": "STATUS_INVALID"},
        }

        self.assertIn("belum terdaftar", cbt_ai.cek_izin_ujian("0000000000", payments)[1])
        self.assertIn("BELUM", cbt_ai.cek_izin_ujian("1111111111", payments)[1])
        self.assertIn("MENUNGGU", cbt_ai.cek_izin_ujian("2222222222", payments)[1])
        self.assertIn("Bukti buram", cbt_ai.cek_izin_ujian("3333333333", payments)[1])
        self.assertEqual(cbt_ai.cek_izin_ujian("4444444444", payments)[0], True)
        self.assertIn("tidak dikenali", cbt_ai.cek_izin_ujian("5555555555", payments)[1])

    def test_student_menu_checks_payment_before_token_login(self):
        """Memastikan menu mahasiswa mengecek pelunasan sebelum meminta token ujian."""
        izin_diperiksa = []
        with patch("builtins.input", side_effect=["1", "1234567890", "4"]):
            with patch.object(
                cbt_ai,
                "cek_izin_ujian",
                side_effect=lambda nim, daftar: (izin_diperiksa.append(nim) or False, "Belum Lunas"),
            ):
                with patch.object(cbt_ai, "proses_login") as proses_login:
                    with contextlib.redirect_stdout(io.StringIO()):
                        cbt_ai.menu_mahasiswa()

        self.assertEqual(izin_diperiksa, ["1234567890"])
        proses_login.assert_not_called()

    def test_student_payment_menu_shows_instructions_and_rejection_reason(self):
        """Memastikan menu pembayaran mahasiswa menampilkan instruksi dan alasan penolakan."""
        self.add_student(status="DITOLAK")
        payments = cbt_ai.muat_pembayaran()
        payments["1234567890"]["alasan_tolak"] = "Nominal transfer kurang."
        cbt_ai.simpan_pembayaran(payments)

        with patch("builtins.input", side_effect=["2", "1234567890", "n", "4"]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cbt_ai.menu_mahasiswa()

        self.assertIn("Instruksi pembayaran: Transfer ke rekening kampus.", output.getvalue())
        self.assertIn("Alasan penolakan: Nominal transfer kurang.", output.getvalue())

    def test_admin_can_edit_and_cancel_an_unsubmitted_invoice(self):
        """Memastikan Admin dapat mengubah dan membatalkan tagihan tanpa pengajuan."""
        self.add_student()
        with patch(
            "builtins.input",
            side_effect=["1234567890", "1", "Nama Baru", "75000", "Instruksi baru"],
        ):
            self.assertTrue(cbt_ai.kelola_tagihan())
        edited = cbt_ai.muat_pembayaran()["1234567890"]
        self.assertEqual(edited["nama"], "Nama Baru")
        self.assertEqual(edited["nominal"], "75000")
        self.assertEqual(edited["instruksi_pembayaran"], "Instruksi baru")

        with patch("builtins.input", side_effect=["1234567890", "2", "y"]):
            self.assertTrue(cbt_ai.kelola_tagihan())
        self.assertEqual(cbt_ai.muat_pembayaran(), {})

    def test_new_question_id_includes_old_essay_ids(self):
        """Memastikan ID baru tidak menggunakan ulang ID yang hanya ada pada jawaban esai lama."""
        bank_soal = [{"id_soal": 2}]
        jawaban_esai = [{"id_soal": 5}]

        self.assertEqual(cbt_ai.buat_id_soal_baru(bank_soal, jawaban_esai), 6)

    def test_essay_weight_is_saved_and_loaded_as_submission_snapshot(self):
        """Memastikan bobot dikirim bersama jawaban dan tersedia kembali untuk koreksi."""
        cbt_ai.simpan_jawaban_esai([{
            "token": "TEST01",
            "nim": "1234567890",
            "id_soal": 7,
            "jawaban": "Jawaban uji",
            "bobot": 60,
            "skor": None,
            "catatan": "",
        }])

        loaded = cbt_ai.muat_jawaban_esai()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["bobot"], 60)

    def test_csv_question_import_supports_pg_and_essay_rows(self):
        """Memastikan unggahan CSV membuat soal PG dan esai dengan validasi dasar."""
        bank_soal = []
        csv_text = (
            "jenis,pertanyaan,opsi_a,opsi_b,opsi_c,opsi_d,kunci,bobot\n"
            "PG,2 + 2?,3,4,5,6,B,40\n"
        )

        result = cbt_ai.impor_soal_csv(bank_soal, "D01", csv_text)
        essay_result = cbt_ai.impor_soal_csv(
            bank_soal,
            "D01",
            "jenis,pertanyaan,kunci,bobot\nESAI,Apa itu fungsi?,Rubrik fungsi,60\n",
        )

        self.assertEqual(result["imported"], 1)
        self.assertEqual(len(result["skipped"]), 0)
        self.assertEqual(essay_result["imported"], 1)
        self.assertEqual(bank_soal[0]["jenis"], "PG")
        self.assertEqual(bank_soal[0]["bobot"], 40)
        self.assertEqual(bank_soal[1]["jenis"], "ESAI")
        self.assertEqual(bank_soal[1]["bobot"], 60)

    def test_essay_regrade_uses_snapshot_weight_and_caps_final_score(self):
        """Memastikan bobot lama membatasi skor dan nilai akhir tidak melebihi 100."""
        rekap = [{
            "token": "TEST01",
            "nim": "1234567890",
            "poin_pg": 80,
            "poin_esai": 0,
            "total_bobot": 100,
            "nilai_akhir": 0,
            "predikat": "E",
            "status_nilai": "MENUNGGU_KOREKSI",
        }]
        esai = [{
            "token": "TEST01",
            "nim": "1234567890",
            "id_soal": 2,
            "jawaban": "Jawaban lama",
            "bobot": 40,
            "skor": 50,
            "catatan": "",
        }]

        self.assertTrue(cbt_ai.perbarui_rekap_dari_esai(rekap, esai, "TEST01", "1234567890"))
        self.assertEqual(esai[0]["skor"], 40)
        self.assertEqual(rekap[0]["poin_esai"], 40)
        self.assertEqual(rekap[0]["nilai_akhir"], 100)
        self.assertEqual(rekap[0]["predikat"], "A")
        self.assertEqual(rekap[0]["status_nilai"], "FINAL")


if __name__ == "__main__":
    unittest.main()
