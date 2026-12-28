-- Jalankan SQL ini di Supabase Dashboard -> SQL Editor
-- Menyimpan setiap tabel CSV CBT-AI sebagai 1 baris JSONB secara atomik.
-- Tidak perlu install library Python tambahan di Vercel (memakai Supabase REST API).

CREATE TABLE IF NOT EXISTS public.cbt_tables (
  table_name text PRIMARY KEY,
  rows jsonb NOT NULL DEFAULT '[]'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Aktifkan RLS agar data aman dari akses langsung browser.
-- Backend Python (Vercel / web_server.py) memakai SUPABASE_SERVICE_ROLE_KEY
-- yang otomatis melewati RLS.
ALTER TABLE public.cbt_tables ENABLE ROW LEVEL SECURITY;

-- Beri hak akses eksplisit ke role backend (service_role) saja.
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.cbt_tables TO service_role;

-- Tabel yang otomatis disimpan di cbt_tables saat backend berjalan:
--   akun_dosen, bank_soal, ujian, pembayaran,
--   pin_mahasiswa, pin_admin, sesi_ujian, jawaban_esai, rekap_nilai
-- jawaban_esai menyimpan bobot snapshot saat mahasiswa mengumpulkan jawaban.
