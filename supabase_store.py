"""Penyimpanan data CBT-AI ke Supabase via REST API (PostgREST).

Menggunakan Python standard library (urllib) sehingga tidak membutuhkan
dependensi pip tambahan di Vercel Serverless Functions.

Environment variables yang didukung:
- SUPABASE_URL               : URL proyek Supabase (mis. https://xxxx.supabase.co)
- SUPABASE_SERVICE_ROLE_KEY  : Disarankan (bypass RLS, khusus backend)
- SUPABASE_KEY               : Alternatif nama env var untuk key
- SUPABASE_TABLE             : Nama tabel (default: cbt_tables)
"""

from datetime import datetime, timezone
import json
import os
import urllib.error
import urllib.parse
import urllib.request


def _get_url():
    """Mengambil URL Supabase dari environment dan menormalkan garis akhirnya."""
    return os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")


def _get_key():
    """Mengambil kunci API Supabase dari nama environment yang didukung."""
    raw = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_KEY", "").strip()
        or os.environ.get("SUPABASE_ANON_KEY", "").strip()
    )
    return raw.strip('"').strip("'")


def _get_table():
    """Mengembalikan nama tabel PostgREST yang dikonfigurasi."""
    return os.environ.get("SUPABASE_TABLE", "cbt_tables").strip() or "cbt_tables"


def is_configured():
    """Mengembalikan True jika SUPABASE_URL dan API key sudah diatur."""
    return bool(_get_url() and _get_key())


def table_key_for(nama_berkas):
    """Ubah nama berkas CSV relatif menjadi nama tabel logis, atau None jika bukan tabel utama."""
    if not nama_berkas or os.path.isabs(nama_berkas):
        return None
    dirname, basename = os.path.split(nama_berkas)
    if dirname:
        return None
    stem, ext = os.path.splitext(basename)
    if ext.lower() != ".csv" or not stem:
        return None
    return stem.lower()


def _headers(extra=None):
    """Menyusun header autentikasi dan header tambahan untuk permintaan Supabase."""
    key = _get_key()
    headers = {
        "apikey": key,
        "Content-Type": "application/json",
    }
    # Legacy JWT service_role key (eyJ...) membutuhkan header Authorization Bearer.
    # Secret key baru Supabase (sb_secret_...) bukan JWT sehingga cukup dikirim lewat apikey.
    if key.count(".") == 2 and not key.startswith("sb_"):
        headers["Authorization"] = f"Bearer {key}"
    if extra:
        headers.update(extra)
    return headers


def _normalize_row_dict(row):
    """Menormalkan nilai satu baris Supabase menjadi teks tanpa spasi tepi."""
    return {
        k: ("" if v is None else str(v).strip())
        for k, v in row.items()
    }


def read_rows(table_name):
    """Membaca baris JSONB untuk table_name dari Supabase.

    Mengembalikan:
    - list[dict] jika data ditemukan di Supabase (bisa list kosong [])
    - None jika row table_name belum pernah dibuat di Supabase
    """
    url = _get_url()
    table = urllib.parse.quote(_get_table(), safe="")
    encoded_name = urllib.parse.quote(table_name, safe="")
    endpoint = f"{url}/rest/v1/{table}?table_name=eq.{encoded_name}&select=rows"

    req = urllib.request.Request(endpoint, headers=_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Supabase read gagal ({exc.code}) untuk '{table_name}': {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gagal terhubung ke Supabase untuk '{table_name}': {exc}") from exc

    if not payload:
        return None
    raw_rows = payload[0].get("rows")
    if not isinstance(raw_rows, list):
        return []
    return [_normalize_row_dict(r) for r in raw_rows if isinstance(r, dict)]


def write_rows(table_name, fieldnames, rows):
    """Menyimpan seluruh baris table_name ke Supabase secara atomik (UPSERT)."""
    url = _get_url()
    table = urllib.parse.quote(_get_table(), safe="")
    endpoint = f"{url}/rest/v1/{table}?on_conflict=table_name"

    normalized = []
    for row in rows:
        item = {}
        for field in fieldnames:
            val = row.get(field, "")
            item[field] = "" if val is None else str(val)
        normalized.append(item)

    body = json.dumps(
        {
            "table_name": table_name,
            "rows": normalized,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=body,
        headers=_headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            return
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Supabase write gagal ({exc.code}) untuk '{table_name}': {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gagal terhubung ke Supabase saat menyimpan '{table_name}': {exc}") from exc
