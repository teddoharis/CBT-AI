(() => {
  "use strict";

  const STORAGE_KEY = "cbt_ai_local_state_v1";
  const EXAM_SESSION_KEY = "cbt_ai_active_exam_v1";
  const MAHASISWA_PIN_STORAGE_KEY = "cbt_ai_mahasiswa_pins_v1";
  const THEME_KEY = "cbt_ai_theme_v1";
  const DEFAULT_EXAM_MINUTES = 30;
  const ADMIN_ID = "ADMIN";
  const ADMIN_PIN = "1234";

  const SEED_STATE = {
    dosen: [
      { id_dosen: "D01", nama: "Bu Desi", pin: "4821" },
      { id_dosen: "D02", nama: "Pak Dadang", pin: "7390" },
    ],
    bank_soal: [
      {
        id_soal: 1,
        id_dosen: "D01",
        jenis: "PG",
        pertanyaan: "Fungsi untuk membaca input?",
        opsi: { A: "print()", B: "input()", C: "len()", D: "int()" },
        kunci: "B",
        bobot: 10,
      },
      {
        id_soal: 2,
        id_dosen: "D01",
        jenis: "ESAI",
        pertanyaan: "Jelaskan beda for dan while!",
        opsi: {},
        kunci: "",
        bobot: 20,
      },
    ],
    ujian: [
      {
        token: "DPUAS01",
        id_dosen: "D01",
        nama_ujian: "UAS Dasar Pemrograman",
        status: "AKTIF",
        durasi_menit: 30,
      },
    ],
    token_fallback: ["CBT2026A", "CBT2026B"],
    pembayaran: [
      {
        nim: "6725301045",
        nama: "Ani Puspita",
        nominal: "50000",
        instruksi_pembayaran: "Hubungi Admin Keuangan untuk instruksi pembayaran.",
        kode_bukti: "TRX-0001",
        status: "LUNAS",
        waktu_pengajuan: "",
        waktu_konfirmasi: "2026-12-01 10:00:00",
      },
      {
        nim: "6725301050",
        nama: "Dimas",
        nominal: "50000",
        instruksi_pembayaran: "Hubungi Admin Keuangan untuk instruksi pembayaran.",
        kode_bukti: "",
        status: "BELUM",
        waktu_pengajuan: "",
        waktu_konfirmasi: "",
      },
      {
        nim: "6726",
        nama: "Tedi Saputra",
        nominal: "50000",
        instruksi_pembayaran: "Hubungi Admin Keuangan untuk instruksi pembayaran.",
        kode_bukti: "trko",
        status: "LUNAS",
        waktu_pengajuan: "",
        waktu_konfirmasi: "2026-12-14 15:20:52",
      },
    ],
    jawaban_esai: [
      {
        token: "DPUAS01",
        nim: "6726",
        id_soal: 2,
        jawaban: "e",
        skor: null,
        catatan: "",
      },
    ],
    rekap_nilai: [
      {
        token: "DPUAS01",
        nim: "6726",
        nama: "Tedi Saputra",
        poin_pg: 0,
        poin_esai: 0,
        total_bobot: 30,
        nilai_akhir: 0.0,
        predikat: "E",
        status_nilai: "MENUNGGU_KOREKSI",
        waktu_selesai: "2026-12-14 15:22:50",
      },
    ],
  };

  const SOAL_CONTOH = [
    {
      pertanyaan: "Fungsi untuk menampilkan output ke layar adalah ...",
      opsi: { A: "input()", B: "len()", C: "print()", D: "type()" },
      kunci: "C",
    },
    {
      pertanyaan: "Simbol untuk komentar satu baris di Python adalah ...",
      opsi: { A: "//", B: "#", C: "/*", D: "--" },
      kunci: "B",
    },
    {
      pertanyaan: "Tipe data untuk bilangan bulat di Python adalah ...",
      opsi: { A: "float", B: "int", C: "str", D: "bool" },
      kunci: "B",
    },
    {
      pertanyaan: "Perulangan yang jumlah iterasinya sudah ditentukan biasanya memakai ...",
      opsi: { A: "for", B: "while", C: "if", D: "def" },
      kunci: "A",
    },
  ];

  const app = {
    liveServer: false,
    authToken: null,
    state: structuredClone(SEED_STATE),
    currentView: "home",
    dosenSession: null,
    dosenAttempts: 0,
    dosenTab: "soal",
    adminAuthenticated: false,
    adminAttempts: 0,
    adminPinInput: "",
    adminTab: "pembayaran",
    editingPaymentNim: null,
    mhsNim: null,
    mhsLoginAttempts: 0,
    mhsTab: "ujian",
    mhsTokenAttempts: 0,
    examSession: null,
    examTimerId: null,
    lastViolationAt: 0,
  };

  // ===== UTILITAS =====
  const $ = (id) => document.getElementById(id);

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function nowTimestamp() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  function hitungPredikat(nilai) {
    if (nilai >= 85) return "A";
    if (nilai >= 75) return "B";
    if (nilai >= 60) return "C";
    if (nilai >= 50) return "D";
    return "E";
  }

  function saranSkorAI(jawaban, kunci, bobot) {
    if (!kunci || !kunci.trim() || !jawaban || !jawaban.trim()) return null;
    const kataKunci = new Set((kunci.toLowerCase().match(/[a-z0-9]+/g) || []));
    const kataJawab = new Set((jawaban.toLowerCase().match(/[a-z0-9]+/g) || []));
    if (kataKunci.size === 0) return null;
    let cocok = 0;
    kataKunci.forEach((k) => {
      if (kataJawab.has(k)) cocok += 1;
    });
    return Number(((cocok / kataKunci.size) * bobot).toFixed(2));
  }

  function badgeStatus(status) {
    const s = String(status || "").toUpperCase();
    const label =
      s === "MENUNGGU_KOREKSI" ? "Sedang diperiksa dosen" :
      s === "FINAL" ? "Nilai sudah keluar" :
      s === "LUNAS" ? "Sudah dibayar" :
      s === "AKTIF" ? "Sedang aktif" :
      s === "MENUNGGU" ? "Menunggu pemeriksaan" :
      s === "DITOLAK" ? "Perlu diperbaiki" :
      s === "BELUM" ? "Belum dibayar" :
      s;
    if (["LUNAS", "AKTIF", "FINAL"].includes(s)) return `<span class="badge badge-ok">${escapeHtml(label)}</span>`;
    if (["MENUNGGU", "MENUNGGU_KOREKSI"].includes(s)) return `<span class="badge badge-warn">${escapeHtml(label)}</span>`;
    return `<span class="badge badge-err">${escapeHtml(label)}</span>`;
  }

  function toast(pesan, isErr = false) {
    const el = document.createElement("div");
    el.className = `toast${isErr ? " err" : ""}`;
    el.textContent = pesan;
    $("toast-container").appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  function tanya(pesan, pakaiInput = false) {
    return new Promise((selesai) => {
      const d = document.createElement("dialog");
      d.className = "dialog-tanya";
      d.innerHTML = `<form method="dialog"><p></p>${pakaiInput ? '<input type="text" />' : ""}
        <div><button class="btn btn-outline" value="batal">Batal</button>
        <button class="btn btn-gold" value="ok">Lanjutkan</button></div></form>`;
      d.querySelector("p").textContent = pesan;
      const input = d.querySelector("input");
      if (input) {
        input.addEventListener("keydown", (e) => {
          if (e.key === "Enter") { e.preventDefault(); d.close("ok"); }
        });
      }
      d.addEventListener("close", () => {
        const ok = d.returnValue === "ok";
        d.remove();
        selesai(input ? (ok ? input.value.trim() : "") : ok);
      });
      document.body.appendChild(d);
      d.showModal();
    });
  }

  // ===== SINKRONISASI DATA (SERVER CSV / LOCAL STORAGE) =====
  function saveLocalState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(app.state));
    } catch (_) {
      // Abaikan jika penyimpanan lokal dibatasi
    }
  }

  function loadLocalState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.bank_soal)) {
          app.state = parsed;
          return;
        }
      }
    } catch (_) {
      // Gunakan seed bawaan
    }
    app.state = structuredClone(SEED_STATE);
    saveLocalState();
  }

  function updateConnectionBadge() {
    const dot = $("connection-dot");
    const label = $("connection-label");
    if (app.liveServer) {
      dot.classList.add("live");
      label.textContent = "Aplikasi siap";
    } else {
      dot.classList.remove("live");
      label.textContent = "Aplikasi siap";
    }
  }

  function shuffleArray(items) {
    const arr = [...items];
    for (let i = arr.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [arr[i], arr[j]] = [arr[j], arr[i]];
    }
    return arr;
  }

  function getUrutanOpsi(soal) {
    const labels = ["A", "B", "C", "D"];
    const order = soal.urutanOpsi;
    return Array.isArray(order) && order.length === labels.length && labels.every((label) => order.includes(label))
      ? order
      : labels;
  }

  function getKunciJawabanAsli(soal, jawabanTampil) {
    const index = ["A", "B", "C", "D"].indexOf(jawabanTampil);
    return index < 0 ? jawabanTampil : getUrutanOpsi(soal)[index];
  }

  function pinAwalMahasiswa(nim) {
    return String(nim).split("").reverse().join("");
  }

  function loadLocalMahasiswaPins() {
    try {
      const saved = JSON.parse(localStorage.getItem(MAHASISWA_PIN_STORAGE_KEY) || "{}");
      if (!saved || typeof saved !== "object" || Array.isArray(saved)) {
        throw new Error("Data PIN lokal tidak valid.");
      }
      return saved;
    } catch {
      throw new Error("Data PIN mahasiswa lokal tidak dapat dibaca.");
    }
  }

  function getLocalMahasiswaPin(nim) {
    const pins = loadLocalMahasiswaPins();
    return typeof pins[nim] === "string" ? pins[nim] : pinAwalMahasiswa(nim);
  }

  function setLocalMahasiswaPin(nim, pin) {
    const pins = loadLocalMahasiswaPins();
    pins[nim] = pin;
    try {
      localStorage.setItem(MAHASISWA_PIN_STORAGE_KEY, JSON.stringify(pins));
    } catch {
      throw new Error("PIN baru gagal disimpan di browser ini.");
    }
  }

  function pinDipakaiMahasiswaLain(nim, pin) {
    const pins = loadLocalMahasiswaPins();
    return app.state.pembayaran.some((mahasiswa) => {
      if (mahasiswa.nim === nim) return false;
      const pinMahasiswa = typeof pins[mahasiswa.nim] === "string"
        ? pins[mahasiswa.nim]
        : pinAwalMahasiswa(mahasiswa.nim);
      return pinMahasiswa === pin;
    });
  }

  function saveActiveExamSession() {
    if (!app.examSession || !app.mhsNim) return;
    try {
      localStorage.setItem(
        EXAM_SESSION_KEY,
        JSON.stringify({
          nim: app.mhsNim,
          ...app.examSession,
        })
      );
    } catch (_) {
      // Abaikan jika penyimpanan lokal dibatasi
    }
    if (app.liveServer) {
      autosaveExamSession();
    }
  }

  function clearActiveExamSession() {
    try {
      localStorage.removeItem(EXAM_SESSION_KEY);
    } catch (_) {}
  }

  function restoreActiveExamSession() {
    try {
      const raw = localStorage.getItem(EXAM_SESSION_KEY);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (!saved || !saved.nim || !saved.token || !Array.isArray(saved.soal) || !saved.endsAt) {
        clearActiveExamSession();
        return;
      }
      const sudahSelesai = app.state.rekap_nilai.some(
        (r) => r.token === saved.token && r.nim === saved.nim
      );
      const bayar = app.state.pembayaran.find((p) => p.nim === saved.nim);
      if (sudahSelesai || !bayar || bayar.status !== "LUNAS") {
        clearActiveExamSession();
        return;
      }

      app.mhsNim = saved.nim;
      app.examSession = {
        token: saved.token,
        namaUjian: saved.namaUjian || `Ujian (${saved.token})`,
        durasiMenit: Math.max(1, Number(saved.durasiMenit || DEFAULT_EXAM_MINUTES)),
        soal: saved.soal,
        index: Math.min(Math.max(0, Number(saved.index || 0)), Math.max(0, saved.soal.length - 1)),
        jawaban: saved.jawaban || {},
        ragu: saved.ragu || {},
        violations: Math.max(0, Number(saved.violations || 0)),
        endsAt: Number(saved.endsAt),
      };

      const nimInput = $("input-mhs-nim");
      if (nimInput) nimInput.value = saved.nim;
      showView("mahasiswa");

      if (Date.now() >= app.examSession.endsAt) {
        toast("Waktu ujian telah habis saat halaman dimuat ulang. Jawaban dikirim otomatis.", true);
        handleSubmitUjian(true);
      } else {
        startExamTimer();
        renderMahasiswa();
        toast(`Sesi ujian ${saved.token} dilanjutkan.`);
      }
    } catch (_) {
      clearActiveExamSession();
    }
  }

  function downloadRekapCsv(rows, filename) {
    if (!rows || rows.length === 0) {
      toast("Belum ada data rekap nilai untuk diekspor.", true);
      return;
    }
    const headers = [
      "token",
      "nim",
      "nama",
      "poin_pg",
      "poin_esai",
      "total_bobot",
      "nilai_akhir",
      "predikat",
      "status_nilai",
      "waktu_selesai",
    ];
    const escapeCell = (val) => {
      const s = String(val ?? "");
      if (/[",\r\n]/.test(s)) {
        return `"${s.replace(/"/g, '""')}"`;
      }
      return s;
    };
    const csvLines = [
      headers.join(","),
      ...rows.map((r) => headers.map((h) => escapeCell(r[h])).join(",")),
    ];
    const blob = new Blob(["\uFEFF" + csvLines.join("\r\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    toast(`Rekap nilai berhasil diekspor ke ${filename}.`);
  }

  async function initData() {
    if (window.location.protocol.startsWith("http")) {
      try {
        const headers = app.authToken ? { Authorization: `Bearer ${app.authToken}` } : {};
        const res = await fetch("/api/state", { cache: "no-store", headers });
        if (res.ok) {
          app.state = await res.json();
          app.liveServer = true;
          updateConnectionBadge();
          renderAll();
          restoreActiveExamSession();
          showRequestedPortal();
          return;
        }
      } catch (_) {
        // Jatuh ke mode lokal jika server API tidak tersedia
      }
    }
    app.liveServer = false;
    loadLocalState();
    updateConnectionBadge();
    renderAll();
    restoreActiveExamSession();
    showRequestedPortal();
  }

  async function apiRequest(method, url, body) {
    const headers = { "Content-Type": "application/json" };
    if (app.authToken) {
      headers.Authorization = `Bearer ${app.authToken}`;
    }
    const res = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(payload.error || "Permintaan gagal diproses.");
    }
    if (payload.state) {
      app.state = payload.state;
    }
    return payload;
  }

  async function logoutBackendSession() {
    if (app.liveServer && app.authToken) {
      try {
        await apiRequest("POST", "/api/logout");
      } catch (_) {}
    }
    app.authToken = null;
  }

  // ===== NAVIGASI VIEW =====
  function showView(name) {
    if (app.examSession && name !== "mahasiswa") {
      toast("Selesaikan ujian terlebih dahulu.", true);
      return;
    }
    if (name === "admin" && !app.adminAuthenticated) {
      name = "admin-login";
    }
    app.currentView = name;
    ["view-home", "view-dosen-login", "view-dosen", "view-mahasiswa-login", "view-mahasiswa", "view-admin-login", "view-admin"].forEach((id) => {
      $(id).classList.toggle("hidden", id !== `view-${name}`);
    });
    $("btn-back-home").classList.toggle("hidden", name === "home");
    renderAll();
  }

  function showRequestedPortal() {
    if (app.examSession) return;
    const portal = new URLSearchParams(window.location.search).get("portal");
    if (portal === "dosen") showView("dosen-login");
    if (portal === "mahasiswa") showView("mahasiswa-login");
    if (portal === "admin") showView("admin-login");
  }

  // ===== RENDER BERANDA =====
  function renderHome() {
    const m = app.state.metrics;
    const totalSoal = m ? m.total_soal : app.state.bank_soal.length;
    const ujianAktif = app.state.ujian.filter((u) => u.status === "AKTIF").length;
    const pesertaLunas = m ? m.total_mahasiswa : app.state.pembayaran.filter((p) => p.status === "LUNAS").length;
    const totalRekap = m ? m.total_ujian : app.state.rekap_nilai.length;

    $("home-metrics").innerHTML = `
      <div class="metric-card">
        <div class="metric-label">Bank Soal</div>
        <div class="metric-value">${totalSoal}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">Ujian Aktif</div>
        <div class="metric-value">${ujianAktif}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">${m ? "Mahasiswa Terdaftar" : "Mahasiswa Lunas"}</div>
        <div class="metric-value">${pesertaLunas}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">${m ? "Total Ujian" : "Ujian Selesai"}</div>
        <div class="metric-value">${totalRekap}</div>
      </div>
    `;
  }

  // ===== RENDER DOSEN =====
  function setDosenTab(tab) {
    app.dosenTab = tab;
    document.querySelectorAll("#dosen-tabs .tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.dosenTab === tab);
      if (btn.dataset.dosenTab === tab) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    ["soal", "ujian", "esai", "rekap"].forEach((t) => {
      $(`dosen-tab-${t}`).classList.toggle("hidden", t !== tab);
    });
    const page = {
      soal: ["Bank Soal", "Buat, cari, dan atur soal untuk ujian."],
      ujian: ["Ujian & Kode Ujian", "Buat kode ujian, tentukan jadwal, dan atur status."],
      esai: ["Koreksi Esai", "Periksa jawaban dan berikan nilai esai."],
      rekap: ["Rekap Nilai", "Tinjau dan ekspor hasil ujian."],
    }[tab];
    if (page) {
      $("dosen-active-title").textContent = page[0];
      $("dosen-subtitle").textContent = page[1];
    }
    renderDosen();
  }

  function setMahasiswaTab(tab) {
    if (app.examSession && tab !== "ujian") {
      toast("Pengaturan akun tidak dapat dibuka saat ujian berlangsung.", true);
      return;
    }
    app.mhsTab = tab;
    document.querySelectorAll("#mhs-tabs .tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mhsTab === tab);
      if (btn.dataset.mhsTab === tab) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    ["ujian", "pengaturan"].forEach((name) => {
      $(`mhs-tab-${name}`).classList.toggle("hidden", name !== tab);
    });
    const page = tab === "pengaturan"
      ? ["Pengaturan Akun", "Perbarui PIN untuk menjaga keamanan akun."]
      : ["Ujian & Nilai", "Status pembayaran, sesi ujian, dan hasil belajar Anda."];
    $("mhs-active-title").textContent = page[0];
    $("mhs-page-subtitle").textContent = page[1];
  }

  function renderDosen() {
    if (!app.dosenSession) return;
    const { id_dosen, nama } = app.dosenSession;
    $("dosen-greeting").textContent = `Selamat datang, ${nama} (${id_dosen})`;
    if ($("dosen-mobile-user")) $("dosen-mobile-user").textContent = `${nama} · ${id_dosen}`;

    // Tab 1: Bank Soal
    const query = ($("search-soal").value || "").trim().toLowerCase();
    const jenisFilter = $("filter-jenis-soal").value;
    const soalDosen = app.state.bank_soal.filter((s) => s.id_dosen === id_dosen);
    const filteredSoal = soalDosen.filter((s) => {
      if (jenisFilter !== "ALL" && s.jenis !== jenisFilter) return false;
      if (query && !s.pertanyaan.toLowerCase().includes(query)) return false;
      return true;
    });

    if (filteredSoal.length === 0) {
      $("dosen-soal-list").innerHTML = `<div class="empty-state">Belum ada soal yang cocok. Tambahkan soal baru atau unggah file CSV, lalu lakukan pencarian lagi.</div>`;
    } else {
      $("dosen-soal-list").innerHTML = filteredSoal
        .map((s) => {
          const opsiHtml =
            s.jenis === "PG"
              ? `<div class="soal-options">
                  ${["A", "B", "C", "D"]
                    .map(
                      (h) =>
                        `<div class="opsi-chip ${s.kunci === h ? "correct" : ""}">
                          <strong>${h}.</strong> ${escapeHtml(s.opsi?.[h] || "")}
                        </div>`
                    )
                    .join("")}
                </div>`
              : `<div class="card-subtitle">Rubrik / Kata Kunci: ${escapeHtml(s.kunci || "Belum diisi (koreksi manual)")}</div>`;

          return `
            <article class="soal-item">
              <div class="soal-item-head">
                <div class="soal-meta">
                  <span class="badge badge-gold">${escapeHtml(s.jenis === "PG" ? "Pilihan ganda" : "Esai")}</span>
                  <span class="badge badge-gold">${escapeHtml(s.jenis)}</span>
                  <span class="card-subtitle">Poin: <strong>${s.bobot}</strong></span>
                </div>
                <div class="toolbar-group">
                  <button class="btn btn-outline btn-sm" data-edit-soal="${s.id_soal}">Ubah</button>
                  <button class="btn btn-danger btn-sm" data-hapus-soal="${s.id_soal}">Hapus</button>
                </div>
              </div>
              <p class="soal-question">${escapeHtml(s.pertanyaan)}</p>
              ${opsiHtml}
            </article>
          `;
        })
        .join("");
    }

    // Tab 2: Ujian & Token
    const ujianDosen = app.state.ujian.filter((u) => u.id_dosen === id_dosen);
    if (ujianDosen.length === 0) {
      $("dosen-ujian-table").innerHTML = `<div class="empty-state">Belum ada ujian. Buka tab Ujian &amp; Kode Ujian, lalu buat ujian baru.</div>`;
    } else {
      $("dosen-ujian-table").innerHTML = `
        <table>
          <thead>
            <tr>
              <th>Kode Ujian</th>
              <th>Nama Ujian</th>
              <th>Durasi</th>
              <th>Jadwal</th>
              <th>Pembahasan</th>
              <th>Status</th>
              <th>Aksi</th>
            </tr>
          </thead>
          <tbody>
            ${ujianDosen
              .map(
                (u) => {
                  const jadwal = (u.waktu_mulai || u.waktu_selesai)
                    ? `${escapeHtml((u.waktu_mulai || "—").replace("T", " "))} s/d ${escapeHtml((u.waktu_selesai || "—").replace("T", " "))}`
                    : "Bebas (selama aktif)";
                  return `
              <tr>
                <td><strong>${escapeHtml(u.token)}</strong></td>
                <td>${escapeHtml(u.nama_ujian)}</td>
                <td>${Number(u.durasi_menit || DEFAULT_EXAM_MINUTES)} menit</td>
                <td style="font-size:12px;">${jadwal}</td>
                <td>
                  <button class="btn btn-outline btn-sm" data-toggle-review="${escapeHtml(u.token)}">
                    ${u.boleh_review ? "Dibuka" : "Tertutup"}
                  </button>
                </td>
                <td>${badgeStatus(u.status)}</td>
                <td>
                  <button class="btn btn-outline btn-sm" data-toggle-ujian="${escapeHtml(u.token)}">
                    ${u.status === "AKTIF" ? "Nonaktifkan" : "Aktifkan"}
                  </button>
                </td>
              </tr>`;
                }
              )
              .join("")}
          </tbody>
        </table>
      `;
    }

    // Tab 3: Koreksi Esai
    const tokenSet = new Set(ujianDosen.map((u) => u.token));
    const soalMap = new Map(app.state.bank_soal.map((s) => [s.id_soal, s]));
    const filterEsai = $("filter-esai-status").value;
    const esaiTarget = app.state.jawaban_esai.filter((e) => {
      const soal = soalMap.get(e.id_soal);
      const milik = tokenSet.has(e.token) || (soal && soal.id_dosen === id_dosen);
      if (!milik) return false;
      if (filterEsai === "PENDING" && e.skor !== null && e.skor !== "") return false;
      return true;
    });

    if (esaiTarget.length === 0) {
      $("dosen-esai-list").innerHTML = `<div class="empty-state">Tidak ada jawaban yang perlu diperiksa. Jawaban baru dari mahasiswa akan tampil di sini.</div>`;
    } else {
      $("dosen-esai-list").innerHTML = esaiTarget
        .map((e, idx) => {
          const soal = soalMap.get(e.id_soal);
          const bobot = e.bobot ?? (soal ? soal.bobot : 20);
          const pertanyaan = soal ? soal.pertanyaan : "Jawaban esai yang belum memiliki soal sumber.";
          const kunci = soal ? soal.kunci : "";
          const saran = saranSkorAI(e.jawaban, kunci, bobot);
          const sudah = e.skor !== null && e.skor !== "";

          return `
            <article class="soal-item">
              <div class="soal-item-head">
                <div class="soal-meta">
                  <span class="badge badge-gold">${escapeHtml(e.token)}</span>
                  <span class="card-subtitle">NIM: <strong>${escapeHtml(e.nim)}</strong></span>
                  ${sudah ? badgeStatus("FINAL") : badgeStatus("MENUNGGU_KOREKSI")}
                </div>
                <span class="card-subtitle">Poin maks.: <strong>${bobot}</strong></span>
              </div>
              <p class="soal-question">${escapeHtml(pertanyaan)}</p>
              ${kunci ? `<p class="card-subtitle" style="margin-bottom:8px;">Rubrik/Kunci: ${escapeHtml(kunci)}</p>` : ""}
              <div class="opsi-chip" style="margin-bottom:12px;">
                <strong>Jawaban Mahasiswa:</strong> ${escapeHtml(e.jawaban)}
              </div>
              ${
                saran !== null
                  ? `<p class="card-subtitle" style="margin-bottom:10px;color:var(--gold-dark);">
                      Saran skor (kata kunci): <strong>${saran} / ${bobot}</strong>
                    </p>`
                  : ""
              }
              <form class="form-grid form-nilai-esai" data-token="${escapeHtml(e.token)}" data-nim="${escapeHtml(e.nim)}" data-idsoal="${e.id_soal}">
                <div class="field">
                  <label for="skor-esai-${idx}">Skor (0 - ${bobot})</label>
                  <input type="number" id="skor-esai-${idx}" min="0" max="${bobot}" step="any" value="${sudah ? e.skor : saran ?? 0}" required />
                </div>
                <div class="field">
                  <label for="catatan-esai-${idx}">Catatan Dosen</label>
                  <input type="text" id="catatan-esai-${idx}" value="${escapeHtml(e.catatan || "")}" placeholder="Catatan koreksi (opsional)" />
                </div>
                <div class="field" style="justify-content:flex-end;">
                  <label>&nbsp;</label>
                  <button type="submit" class="btn btn-gold btn-sm">Simpan Nilai</button>
                </div>
              </form>
            </article>
          `;
        })
        .join("");
    }

    // Tab 4: Rekap Nilai
    const rekapDosen = app.state.rekap_nilai.filter((r) => tokenSet.has(r.token));
    const avg = rekapDosen.length
      ? (rekapDosen.reduce((acc, r) => acc + Number(r.nilai_akhir || 0), 0) / rekapDosen.length).toFixed(2)
      : "0.00";
    const tertinggi = rekapDosen.length
      ? Math.max(...rekapDosen.map((r) => Number(r.nilai_akhir || 0))).toFixed(2)
      : "0.00";

    $("dosen-rekap-metrics").innerHTML = `
      <div class="metric-card">
        <div class="metric-label">Jumlah Peserta</div>
        <div class="metric-value">${rekapDosen.length}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">Rata-rata Nilai</div>
        <div class="metric-value">${avg}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">Nilai Tertinggi</div>
        <div class="metric-value">${tertinggi}</div>
      </div>
    `;

    if (rekapDosen.length === 0) {
      $("dosen-rekap-table").innerHTML = `<div class="empty-state">Belum ada nilai. Nilai akan tampil setelah mahasiswa menyelesaikan ujian dan esai diperiksa.</div>`;
    } else {
      $("dosen-rekap-table").innerHTML = `
        <table>
          <thead>
            <tr>
              <th>Kode Ujian</th>
              <th>NIM</th>
              <th>Nama</th>
              <th>PG</th>
              <th>Esai</th>
              <th>Poin</th>
              <th>Nilai Akhir</th>
              <th>Predikat</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${rekapDosen
              .map(
                (r) => `
              <tr>
                <td><strong>${escapeHtml(r.token)}</strong></td>
                <td>${escapeHtml(r.nim)}</td>
                <td>${escapeHtml(r.nama)}</td>
                <td>${r.poin_pg}</td>
                <td>${r.poin_esai}</td>
                <td>${r.total_bobot}</td>
                <td><strong>${Number(r.nilai_akhir).toFixed(2)}</strong></td>
                <td><span class="badge badge-gold">${escapeHtml(r.predikat)}</span></td>
                <td>${badgeStatus(r.status_nilai)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      `;
    }
  }

  // ===== RENDER MAHASISWA =====
  function updateStudentSteps(bayar) {
    const steps = document.querySelectorAll("#mhs-progress-steps [data-mhs-step]");
    if (!steps.length) return;
    let active = "bayar";
    if (bayar?.status === "LUNAS") active = "kode";
    if (app.examSession) active = "kerjakan";
    const hasResult = app.state.rekap_nilai.some((r) => r.nim === app.mhsNim);
    if (hasResult) active = "nilai";

    const order = ["bayar", "kode", "kerjakan", "nilai"];
    const activeIndex = order.indexOf(active);
    steps.forEach((step, index) => {
      step.classList.toggle("active", index === activeIndex);
      step.classList.toggle("done", index < activeIndex);
      step.setAttribute("aria-current", index === activeIndex ? "step" : "false");
    });
  }

  function renderMahasiswa() {
    syncExamLock();
    if (app.examSession) app.mhsTab = "ujian";
    setMahasiswaTab(app.mhsTab);
    const statusPanel = $("mhs-status-panel");
    const tokenCard = $("mhs-token-card");
    const examWorkspace = $("mhs-exam-workspace");
    const nilaiCard = $("mhs-nilai-card");
    const logoutBtn = $("btn-mhs-logout");
    const refreshPaymentBtn = $("btn-refresh-pembayaran");

    if (logoutBtn) {
      logoutBtn.classList.toggle("hidden", !app.mhsNim);
    }
    if (refreshPaymentBtn) {
      refreshPaymentBtn.classList.toggle("hidden", !app.mhsNim || !app.liveServer);
    }

    if (!app.mhsNim) {
      $("mhs-sidebar-name").textContent = "Mahasiswa";
      $("mhs-sidebar-nim").textContent = "Akun ujian";
      statusPanel.classList.add("hidden");
      tokenCard.classList.add("hidden");
      examWorkspace.classList.add("hidden");
      nilaiCard.classList.add("hidden");
      updateStudentSteps(null);
      return;
    }

    const bayar = app.state.pembayaran.find((p) => p.nim === app.mhsNim);
    statusPanel.classList.remove("hidden");

    if (!bayar) {
      $("mhs-sidebar-name").textContent = "Mahasiswa";
      $("mhs-sidebar-nim").textContent = `NIM ${app.mhsNim}`;
      statusPanel.innerHTML = `
        <div class="hint-box">
          NIM <strong>${escapeHtml(app.mhsNim)}</strong> belum terdaftar pada data pembayaran. Silakan hubungi Admin.
        </div>
      `;
      tokenCard.classList.add("hidden");
      examWorkspace.classList.add("hidden");
      nilaiCard.classList.add("hidden");
      updateStudentSteps(null);
      return;
    }

    $("mhs-sidebar-name").textContent = bayar.nama;
    $("mhs-sidebar-nim").textContent = `NIM ${bayar.nim}`;
    if ($("mhs-mobile-user")) $("mhs-mobile-user").textContent = `${bayar.nama} · ${bayar.nim}`;
    const isLunas = bayar.status === "LUNAS";
    const isMenunggu = bayar.status === "MENUNGGU";
    statusPanel.innerHTML = `
      <div class="soal-item" style="margin-top: 8px;">
        <div class="soal-item-head">
          <div class="soal-meta">
            <strong>${escapeHtml(bayar.nama)}</strong>
            <span class="card-subtitle">NIM ${escapeHtml(bayar.nim)}</span>
            ${badgeStatus(bayar.status)}
          </div>
          <span class="card-subtitle">Tagihan: <strong>Rp${Number(bayar.nominal || 0).toLocaleString("id-ID")}</strong></span>
        </div>
        <div class="hint-box" style="margin-top:12px;">
          <strong>Instruksi Pembayaran</strong>
          <p style="white-space:pre-line;margin:6px 0 0;">${escapeHtml(bayar.instruksi_pembayaran || "Hubungi Admin Keuangan untuk instruksi pembayaran.")}</p>
        </div>
        ${
          isLunas
            ? `<p class="card-subtitle" style="margin-top:12px;">Nomor bukti transfer <strong>${escapeHtml(bayar.kode_bukti || "-")}</strong> sudah diterima${bayar.waktu_konfirmasi ? ` pada ${escapeHtml(bayar.waktu_konfirmasi)}` : ""}. Sekarang masukkan kode ujian.</p>`
            : isMenunggu
              ? `<div class="hint-box" style="margin-top:12px;">
                  Nomor bukti transfer <strong>${escapeHtml(bayar.kode_bukti || "-")}</strong> sudah dikirim${bayar.waktu_pengajuan ? ` pada ${escapeHtml(bayar.waktu_pengajuan)}` : ""}.
                  Tunggu pemeriksaan Admin Keuangan. Kirim ulang hanya jika pengajuan ditolak.
                </div>`
              : `<form id="form-kirim-bukti" class="toolbar" style="margin-top:12px;margin-bottom:0;">
                <div class="toolbar-group" style="flex:1;">
                  <input type="text" id="input-kode-bukti" placeholder="Contoh: TRX-000123" value="${escapeHtml(bayar.status === "DITOLAK" ? bayar.kode_bukti || "" : "")}" style="max-width:320px;" required />
                  <button type="submit" class="btn btn-gold btn-sm">${bayar.status === "DITOLAK" ? "Kirim Ulang Bukti" : "Kirim Bukti Transfer"}</button>
                </div>
                ${bayar.status === "DITOLAK" ? `<span class="card-subtitle">Bukti sebelumnya perlu diperbaiki: <strong>${escapeHtml(bayar.alasan_tolak || "Periksa kembali pembayaran Anda.")}</strong>. Perbaiki nomor bukti lalu kirim ulang.</span>` : `<small class="field-help">Salin nomor bukti dari struk atau aplikasi bank. Contoh: TRX-000123</small>`}
              </form>`
        }
      </div>
    `;

    const buktiForm = $("form-kirim-bukti");
    if (buktiForm) {
      buktiForm.addEventListener("submit", handleSubmitBuktiBayar);
    }
    updateStudentSteps(bayar);

    if (app.examSession) {
      tokenCard.classList.add("hidden");
      examWorkspace.classList.remove("hidden");
      renderExamWorkspace();
    } else {
      examWorkspace.classList.add("hidden");
      tokenCard.classList.toggle("hidden", !isLunas);
    }

    const riwayat = app.state.rekap_nilai.filter((r) => r.nim === app.mhsNim);
    nilaiCard.classList.remove("hidden");
    $("mhs-nilai-subtitle").textContent = `NIM ${bayar.nim} — ${bayar.nama}`;
    if (riwayat.length === 0) {
      $("mhs-nilai-table").innerHTML = `<div class="empty-state">Belum ada nilai. Selesaikan langkah Bayar dan masukkan kode ujian untuk memulai.</div>`;
    } else {
      $("mhs-nilai-table").innerHTML = `
        <table>
          <thead>
            <tr>
              <th>Kode Ujian</th>
              <th>Pilihan Ganda</th>
              <th>Poin Esai</th>
              <th>Total Poin</th>
              <th>Nilai Akhir</th>
              <th>Predikat</th>
              <th>Status</th>
              <th>Waktu Selesai</th>
              <th>Pembahasan</th>
            </tr>
          </thead>
          <tbody>
            ${riwayat
              .map((r) => {
                const u = app.state.ujian.find((item) => item.token === r.token);
                const bisaReview = !u || Boolean(u.boleh_review);
                return `
              <tr>
                <td><strong>${escapeHtml(r.token)}</strong></td>
                <td>${r.status_nilai === "FINAL" ? r.poin_pg : "—"}</td>
                <td>${r.status_nilai === "FINAL" ? r.poin_esai : "—"}</td>
                <td>${r.status_nilai === "FINAL" ? r.total_bobot : "—"}</td>
                <td><strong>${r.status_nilai === "FINAL" ? Number(r.nilai_akhir).toFixed(2) : "Sedang diperiksa dosen"}</strong></td>
                <td>${r.status_nilai === "FINAL" ? `<span class="badge badge-gold">${escapeHtml(r.predikat)}</span>` : "—"}</td>
                <td>${badgeStatus(r.status_nilai)}</td>
                <td>${escapeHtml(r.waktu_selesai)}</td>
                <td>${
                  bisaReview
                    ? `<button type="button" class="btn btn-outline btn-sm" data-review-token="${escapeHtml(r.token)}">Lihat Pembahasan</button>`
                    : `<span class="card-subtitle">Tertutup</span>`
                }</td>
              </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      `;
    }
  }

  function formatDuration(seconds) {
    const safe = Math.max(0, Math.floor(seconds));
    const mins = Math.floor(safe / 60);
    const secs = safe % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }

  function stopExamTimer() {
    if (app.examTimerId !== null) {
      clearInterval(app.examTimerId);
      app.examTimerId = null;
    }
  }

  function updateExamTimerUI() {
    const sess = app.examSession;
    const box = $("exam-timer-box");
    const display = $("exam-timer-display");
    const statusEl = $("exam-timer-status");
    if (!sess || !box || !display) return 0;

    const remaining = Math.max(0, Math.ceil((sess.endsAt - Date.now()) / 1000));
    display.textContent = formatDuration(remaining);
    const isDanger = remaining <= 60;
    const isWarning = !isDanger && remaining <= 300;
    box.classList.toggle("warning", isWarning);
    box.classList.toggle("danger", isDanger);
    if (statusEl) {
      statusEl.textContent = isDanger ? "Sisa ≤ 1 Menit" : isWarning ? "Sisa ≤ 5 Menit" : "Normal";
    }
    return remaining;
  }

  function startExamTimer() {
    stopExamTimer();
    updateExamTimerUI();
    app.examTimerId = setInterval(() => {
      if (!app.examSession) {
        stopExamTimer();
        return;
      }
      const remaining = updateExamTimerUI();
      if (remaining <= 0) {
        stopExamTimer();
        toast(`Waktu ujian ${app.examSession.durasiMenit || DEFAULT_EXAM_MINUTES} menit habis. Jawaban dikirim otomatis.`, true);
        handleSubmitUjian(true);
      }
    }, 1000);
  }

  function renderExamViolationUI() {
    const sess = app.examSession;
    const countEl = $("exam-violation-count");
    const pillEl = $("exam-violation-pill");
    const bannerEl = $("exam-violation-banner");
    if (!sess) return;
    const count = Number(sess.violations || 0);
    if (countEl) countEl.textContent = String(count);
    if (pillEl) pillEl.classList.toggle("has-violation", count > 0);
    if (bannerEl) {
      bannerEl.classList.toggle("hidden", count === 0);
      if (count > 0) {
        bannerEl.textContent = `Peringatan: Anda tercatat berpindah tab atau keluar halaman ujian sebanyak ${count} kali. Harap tetap berada di halaman ujian.`;
      }
    }
  }

  const MAKS_PELANGGARAN = 3;
  const bisaFullscreen = () => Boolean(document.fullscreenEnabled);

  function masukFullscreen() {
    if (!bisaFullscreen() || document.fullscreenElement) return;
    document.documentElement.requestFullscreen().catch(() => {});
  }

  // Penutup soal selama ujian tidak dalam mode layar penuh
  function syncExamLock() {
    const aktif = Boolean(app.examSession);
    document.body.classList.toggle("ujian-aktif", aktif);
    $("mhs-identity-card").classList.toggle("hidden", aktif);
    let kunci = $("exam-lock");
    if (!kunci) {
      kunci = document.createElement("div");
      kunci.id = "exam-lock";
      kunci.style.cssText =
        "position:fixed;inset:0;z-index:55;background:#1c1917;color:#fff;display:none;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:24px;text-align:center;";
      kunci.innerHTML = `<h2>Ujian dikunci</h2>
        <p>Kembali ke layar penuh untuk melanjutkan. Waktu tetap berjalan.</p>
        <button type="button" class="btn btn-gold">Lanjutkan Ujian</button>`;
      kunci.querySelector("button").addEventListener("click", masukFullscreen);
      document.body.appendChild(kunci);
    }
    kunci.style.display = aktif && bisaFullscreen() && !document.fullscreenElement ? "flex" : "none";
    if (!aktif && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }

  function recordExamViolation() {
    if (!app.examSession || app.currentView !== "mahasiswa") return;
    const now = Date.now();
    if (now - app.lastViolationAt < 800) return;
    app.lastViolationAt = now;
    app.examSession.violations = Number(app.examSession.violations || 0) + 1;
    saveActiveExamSession();
    renderExamViolationUI();
    toast(
      `Peringatan! Terdeteksi pindah tab/keluar halaman. Total pelanggaran: ${app.examSession.violations}`,
      true
    );
    if (app.examSession.violations >= MAKS_PELANGGARAN) {
      toast("Batas pelanggaran tercapai. Jawaban dikirim otomatis.", true);
      handleSubmitUjian(true);
    }
  }

  function renderExamNav() {
    const sess = app.examSession;
    if (!sess) return;
    const total = sess.soal.length;
    const idx = sess.index;
    const dijawabCount = sess.soal.filter((s) => String(sess.jawaban[s.id_soal] || "").trim() !== "").length;
    const raguCount = sess.soal.filter((s) => Boolean(sess.ragu?.[s.id_soal])).length;

    $("exam-subtitle").textContent =
      `Kode ujian: ${sess.token} • Terjawab ${dijawabCount}/${total} • Ragu-ragu ${raguCount}`;
    $("exam-progress-fill").style.width = `${Math.round((dijawabCount / total) * 100)}%`;
    $("exam-nav-summary").textContent = `${dijawabCount}/${total} terjawab`;

    $("exam-nav-pills").innerHTML = sess.soal
      .map((s, i) => {
        const answered = String(sess.jawaban[s.id_soal] || "").trim() !== "";
        const isDoubt = Boolean(sess.ragu?.[s.id_soal]);
        let statusText = "Belum";
        if (isDoubt) statusText = "Ragu";
        else if (answered) statusText = s.jenis === "PG" ? sess.jawaban[s.id_soal] : "Isi";

        const cls = [
          "nav-item-btn",
          isDoubt ? "doubt" : answered ? "answered" : "",
          i === idx ? "current" : "",
        ]
          .filter(Boolean)
          .join(" ");

        return `
          <button type="button" class="${cls}" data-exam-goto="${i}" title="Soal ${i + 1}">
            <span>${i + 1}</span>
            <span class="nav-item-status">${escapeHtml(statusText)}</span>
          </button>`;
      })
      .join("");
  }

  function renderExamWorkspace() {
    const sess = app.examSession;
    if (!sess) return;
    const total = sess.soal.length;
    const idx = sess.index;
    const soal = sess.soal[idx];
    const isDoubt = Boolean(sess.ragu?.[soal.id_soal]);

    $("exam-title").textContent = sess.namaUjian;
    $("exam-progress-badge").textContent = `Soal ${idx + 1} / ${total}`;
        updateExamTimerUI();
    renderExamViolationUI();
    renderExamNav();

    const currentAnswer = sess.jawaban[soal.id_soal] || "";
    const doubtBadge = isDoubt ? `<span class="badge badge-warn">Ragu-ragu</span>` : "";
    if (soal.jenis === "PG") {
      const urutanOpsi = getUrutanOpsi(soal);
      $("exam-question-stage").innerHTML = `
        <div class="soal-meta" style="margin-bottom: 10px;">
          <span class="badge badge-gold">Pilihan Ganda</span>
          <span class="card-subtitle">Poin: ${soal.bobot}</span>
          ${doubtBadge}
        </div>
        <p class="soal-question" style="font-size: 16.5px; margin-bottom: 16px;">${escapeHtml(soal.pertanyaan)}</p>
        <div>
          ${["A", "B", "C", "D"]
            .map((label, index) => {
              const originalKey = urutanOpsi[index];
              return `
            <div class="exam-option ${currentAnswer === label ? "selected" : ""}" data-select-pg="${label}">
              <div class="exam-option-key">${label}</div>
              <div>${escapeHtml(soal.opsi?.[originalKey] || "")}</div>
            </div>`;
            })
            .join("")}
        </div>
      `;
    } else {
      $("exam-question-stage").innerHTML = `
        <div class="soal-meta" style="margin-bottom: 10px;">
          <span class="badge badge-gold">Esai</span>
          <span class="card-subtitle">Poin: ${soal.bobot}</span>
          ${doubtBadge}
        </div>
        <p class="soal-question" style="font-size: 16.5px; margin-bottom: 14px;">${escapeHtml(soal.pertanyaan)}</p>
        <div class="field">
          <label for="exam-esai-input">Jawaban Esai Anda</label>
          <textarea id="exam-esai-input" placeholder="Tuliskan jawaban lengkap Anda di sini...">${escapeHtml(currentAnswer)}</textarea>
        </div>
      `;
      $("exam-esai-input").addEventListener("input", (e) => {
        sess.jawaban[soal.id_soal] = e.target.value;
        saveActiveExamSession();
        renderExamNav();
      });
    }

    const doubtBtn = $("btn-exam-doubt");
    doubtBtn.classList.toggle("active", isDoubt);
    doubtBtn.textContent = isDoubt ? "Batal Ragu-ragu" : "Ragu-ragu";
    $("btn-exam-prev").disabled = idx === 0;
    $("btn-exam-next").disabled = idx === total - 1;
  }

  // ===== RENDER ADMIN =====
  function setAdminTab(tab) {
    app.adminTab = tab;
    document.querySelectorAll("#admin-tabs .tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.adminTab === tab);
      if (btn.dataset.adminTab === tab) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    ["pembayaran", "dosen", "monitoring"].forEach((t) => {
      $(`admin-tab-${t}`).classList.toggle("hidden", t !== tab);
    });
    const page = {
      pembayaran: ["Bayar", "Daftarkan tagihan dan periksa bukti pembayaran mahasiswa."],
      dosen: ["Dosen", "Kelola akun dosen dan keamanan Admin."],
      monitoring: ["Pantau", "Pantau ujian aktif dan rekap nilai."],
    }[tab];
    if (page) {
      $("admin-active-title").textContent = page[0];
      $("admin-page-subtitle").textContent = page[1];
    }
    renderAdmin();
  }

  function renderAdmin() {
    // Tab Pembayaran
    if (app.state.pembayaran.length === 0) {
      $("admin-pembayaran-table").innerHTML = `<div class="empty-state">Belum ada tagihan. Isi form tambah tagihan di bagian atas untuk mulai mendaftarkan mahasiswa.</div>`;
    } else {
      const pembayaranUrut = [...app.state.pembayaran].sort((a, b) => {
        const statusOrder = { MENUNGGU: 0, DITOLAK: 1, BELUM: 2, LUNAS: 3 };
        const statusDiff = (statusOrder[a.status] ?? 4) - (statusOrder[b.status] ?? 4);
        if (statusDiff) return statusDiff;
        if (a.status === "MENUNGGU" && b.status === "MENUNGGU") {
          return String(b.waktu_pengajuan || "").localeCompare(String(a.waktu_pengajuan || ""));
        }
        return a.nama.localeCompare(b.nama, "id");
      });
      const jumlahMenunggu = pembayaranUrut.filter((p) => p.status === "MENUNGGU").length;
      $("admin-pembayaran-table").innerHTML = `
        <div class="hint-box" style="margin-bottom:14px;">
          Pengajuan menunggu verifikasi: <strong>${jumlahMenunggu}</strong>. Pengajuan terbaru ditampilkan lebih dahulu.
        </div>
        <table>
          <thead>
            <tr>
              <th>NIM</th>
              <th>Nama</th>
              <th>Nominal</th>
              <th>Instruksi Pembayaran</th>
              <th>Nomor Bukti Transfer</th>
              <th>Status</th>
              <th>Diajukan</th>
              <th>Keputusan Admin</th>
              <th>Aksi</th>
            </tr>
          </thead>
          <tbody>
            ${pembayaranUrut
              .map((p) => {
                const statusActions = p.status === "LUNAS"
                  ? `<span class="card-subtitle">Terverifikasi</span>`
                  : p.status === "MENUNGGU" && p.kode_bukti
                    ? `<button class="btn btn-gold btn-sm" data-konfirmasi-bayar="${escapeHtml(p.nim)}">Setujui Pembayaran</button>
                       <button class="btn btn-outline btn-sm" data-tolak-bayar="${escapeHtml(p.nim)}">Tolak Pengajuan</button>`
                    : p.status === "MENUNGGU"
                      ? `<span class="card-subtitle">Bukti belum lengkap; minta mahasiswa memperbaiki dan mengirim ulang.</span>`
                      : p.status === "DITOLAK"
                        ? `<span class="card-subtitle">Ditolak${p.alasan_tolak ? ` (${escapeHtml(p.alasan_tolak)})` : ""}</span>`
                        : `<span class="card-subtitle">Menunggu pengajuan mahasiswa</span>`;
                const invoiceActions = ["BELUM", "DITOLAK"].includes(p.status)
                  ? `<button class="btn btn-outline btn-sm" data-edit-tagihan="${escapeHtml(p.nim)}">Ubah Tagihan</button>`
                  : "";
                const cancelAction = p.status === "BELUM" && !p.kode_bukti
                  ? `<button class="btn btn-outline btn-sm" data-batal-tagihan="${escapeHtml(p.nim)}">Batalkan Tagihan</button>`
                  : "";
                const deleteAccountAction = `<button class="btn btn-danger btn-sm" data-hapus-mahasiswa="${escapeHtml(p.nim)}">Hapus Akun</button>`;
                return `
              <tr>
                <td><strong>${escapeHtml(p.nim)}</strong></td>
                <td>${escapeHtml(p.nama)}</td>
                <td>Rp${Number(p.nominal || 0).toLocaleString("id-ID")}</td>
                <td>${escapeHtml(p.instruksi_pembayaran || "-")}</td>
                <td>${escapeHtml(p.kode_bukti || "-")}</td>
                <td>${badgeStatus(p.status)}</td>
                <td>${escapeHtml(p.waktu_pengajuan || "-")}</td>
                <td>${escapeHtml(p.waktu_konfirmasi || "-")}</td>
                <td><div style="display:flex;flex-wrap:wrap;gap:6px;min-width:190px;">${statusActions}${invoiceActions}${cancelAction}${deleteAccountAction}</div></td>
              </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      `;
    }

    // Tab Verifikasi Pembayaran
    const pengajuanMenunggu = [...app.state.pembayaran]
      .filter((p) => p.status === "MENUNGGU")
      .sort((a, b) => String(b.waktu_pengajuan || "").localeCompare(String(a.waktu_pengajuan || ""), "id"));
    if (pengajuanMenunggu.length === 0) {
      $("admin-verifikasi-table").innerHTML = `<div class="empty-state">Tidak ada bukti yang perlu diperiksa. Pengajuan baru akan tampil di halaman ini.</div>`;
      if ($("admin-verifikasi-inline-table")) {
        $("admin-verifikasi-inline-table").innerHTML = `<div class="empty-state">Tidak ada bukti yang perlu diperiksa.</div>`;
      }
    } else {
      $("admin-verifikasi-table").innerHTML = `
        <table>
          <thead>
            <tr>
              <th>NIM</th>
              <th>Nama Mahasiswa</th>
              <th>Nominal</th>
              <th>Nomor Bukti Transfer</th>
              <th>Waktu Pengajuan</th>
              <th>Aksi</th>
            </tr>
          </thead>
          <tbody>
            ${pengajuanMenunggu.map((p) => `
              <tr>
                <td><strong>${escapeHtml(p.nim)}</strong></td>
                <td>${escapeHtml(p.nama)}</td>
                <td>Rp${Number(p.nominal || 0).toLocaleString("id-ID")}</td>
                <td>${escapeHtml(p.kode_bukti || "-")}</td>
                <td>${escapeHtml(p.waktu_pengajuan || "-")}</td>
                <td>
                  <div style="display:flex;flex-wrap:wrap;gap:6px;">
                    <button class="btn btn-gold btn-sm" data-konfirmasi-bayar="${escapeHtml(p.nim)}">Setujui</button>
                    <button class="btn btn-outline btn-sm" data-tolak-bayar="${escapeHtml(p.nim)}">Tolak</button>
                  </div>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
      if ($("admin-verifikasi-inline-table")) {
        $("admin-verifikasi-inline-table").innerHTML = $("admin-verifikasi-table").innerHTML;
      }
    }

    // Tab Akun Dosen
    $("admin-dosen-table").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>ID Dosen</th>
            <th>Nama Dosen</th>
            <th>Jumlah Soal</th>
          </tr>
        </thead>
        <tbody>
          ${app.state.dosen
            .map((d) => {
              const count = app.state.bank_soal.filter((s) => s.id_dosen === d.id_dosen).length;
              return `
                <tr>
                  <td><strong>${escapeHtml(d.id_dosen)}</strong></td>
                  <td>${escapeHtml(d.nama)}</td>
                  <td>${count} soal</td>
                </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    `;

    // Tab Monitoring
    $("admin-ujian-table").innerHTML = app.state.ujian.length
      ? `<table>
          <thead>
            <tr><th>Kode Ujian</th><th>ID Dosen</th><th>Nama Ujian</th><th>Durasi</th><th>Status</th></tr>
          </thead>
          <tbody>
            ${app.state.ujian
              .map(
                (u) => `
              <tr>
                <td><strong>${escapeHtml(u.token)}</strong></td>
                <td>${escapeHtml(u.id_dosen)}</td>
                <td>${escapeHtml(u.nama_ujian)}</td>
                <td>${Number(u.durasi_menit || DEFAULT_EXAM_MINUTES)} menit</td>
                <td>${badgeStatus(u.status)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`
      : `<div class="empty-state">Belum ada ujian. Dosen dapat membuat ujian dari dashboard dosen.</div>`;

    $("admin-rekap-table").innerHTML = app.state.rekap_nilai.length
      ? `<table>
          <thead>
            <tr><th>Kode Ujian</th><th>NIM</th><th>Nama</th><th>Pilihan Ganda</th><th>Esai</th><th>Nilai Akhir</th><th>Predikat</th><th>Status</th><th>Aksi</th></tr>
          </thead>
          <tbody>
            ${app.state.rekap_nilai
              .map(
                (r) => `
              <tr>
                <td><strong>${escapeHtml(r.token)}</strong></td>
                <td>${escapeHtml(r.nim)}</td>
                <td>${escapeHtml(r.nama)}</td>
                <td>${r.poin_pg}</td>
                <td>${r.poin_esai}</td>
                <td><strong>${Number(r.nilai_akhir).toFixed(2)}</strong></td>
                <td><span class="badge badge-gold">${escapeHtml(r.predikat)}</span></td>
                <td>${badgeStatus(r.status_nilai)}</td>
                <td><button type="button" class="btn btn-outline btn-sm" data-reset-rekap-nim="${escapeHtml(r.nim)}" data-reset-rekap-token="${escapeHtml(r.token)}">Reset Ujian</button></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`
      : `<div class="empty-state">Belum ada nilai. Rekap muncul setelah mahasiswa menyelesaikan ujian.</div>`;
  }

  function renderAll() {
    renderHome();
    if (app.currentView === "dosen") renderDosen();
    if (app.currentView === "mahasiswa") renderMahasiswa();
    if (app.currentView === "admin") renderAdmin();
  }

  // ===== MODAL SOAL =====
  function syncModalSoalFields() {
    const jenis = $("soal-jenis").value;
    const isPG = jenis === "PG";
    $("soal-pg-fields").classList.toggle("hidden", !isPG);
    $("soal-esai-fields").classList.toggle("hidden", isPG);
    ["soal-opsi-a", "soal-opsi-b", "soal-opsi-c", "soal-opsi-d"].forEach((id) => {
      $(id).required = isPG;
    });
  }

  function openSoalModal(soal = null) {
    $("modal-soal-title").textContent = soal ? `Ubah Soal #${soal.id_soal}` : "Tambah Soal Baru";
    $("soal-edit-id").value = soal ? String(soal.id_soal) : "";
    $("soal-jenis").value = soal ? soal.jenis : "PG";
    $("soal-jenis").disabled = Boolean(soal);
    $("soal-bobot").value = soal ? soal.bobot : 10;
    $("soal-pertanyaan").value = soal ? soal.pertanyaan : "";
    $("soal-opsi-a").value = soal?.opsi?.A || "";
    $("soal-opsi-b").value = soal?.opsi?.B || "";
    $("soal-opsi-c").value = soal?.opsi?.C || "";
    $("soal-opsi-d").value = soal?.opsi?.D || "";
    $("soal-kunci-pg").value = soal?.jenis === "PG" ? soal.kunci || "A" : "A";
    $("soal-kunci-esai").value = soal?.jenis === "ESAI" ? soal.kunci || "" : "";
    syncModalSoalFields();
    $("modal-soal").classList.remove("hidden");
  }

  function closeSoalModal() {
    $("modal-soal").classList.add("hidden");
  }

  function closeExamSummaryModal() {
    const modal = $("modal-exam-summary");
    if (modal) modal.classList.add("hidden");
  }

  function openExamSummaryModal() {
    const sess = app.examSession;
    if (!sess) return;

    let dijawab = 0;
    let ragu = 0;
    let belum = 0;

    const pillsHtml = sess.soal
      .map((s, i) => {
        const answered = String(sess.jawaban[s.id_soal] || "").trim() !== "";
        const isDoubt = Boolean(sess.ragu?.[s.id_soal]);
        let cls = "nav-item-btn";
        let label = "Belum";
        if (isDoubt) {
          ragu += 1;
          cls += " doubt";
          label = "Ragu";
        } else if (answered) {
          dijawab += 1;
          cls += " answered";
          label = s.jenis === "PG" ? sess.jawaban[s.id_soal] : "Terisi";
        } else {
          belum += 1;
        }
        return `
          <button type="button" class="${cls}" data-summary-goto="${i}">
            <span>#${i + 1}</span>
            <span class="nav-item-status">${escapeHtml(label)}</span>
          </button>`;
      })
      .join("");

    $("modal-summary-subtitle").textContent = `${sess.namaUjian} (${sess.token})`;
    $("exam-summary-stats").innerHTML = `
      <div class="summary-stat-card ok">
        <span>Sudah Dijawab</span>
        <strong>${dijawab}</strong>
      </div>
      <div class="summary-stat-card warn">
        <span>Ragu-ragu</span>
        <strong>${ragu}</strong>
      </div>
      <div class="summary-stat-card empty">
        <span>Belum Dijawab</span>
        <strong>${belum}</strong>
      </div>
    `;

    const warnNotes = [];
    if (belum > 0) warnNotes.push(`${belum} soal belum dijawab`);
    if (ragu > 0) warnNotes.push(`${ragu} soal masih ditandai ragu-ragu`);
    if ((sess.violations || 0) > 0) warnNotes.push(`tercatat ${sess.violations}x pelanggaran pindah tab`);

    const warnBox = $("exam-summary-warning");
    if (warnNotes.length > 0) {
      warnBox.textContent = `Perhatian: ${warnNotes.join(", ")}.`;
      warnBox.classList.remove("hidden");
    } else {
      warnBox.classList.add("hidden");
    }

    $("exam-summary-grid").innerHTML = pillsHtml;
    $("modal-exam-summary").classList.remove("hidden");
  }

  // ===== AKSI & EVENT HANDLERS =====
  function gagalLoginMahasiswa(message) {
    app.mhsLoginAttempts += 1;
    const sisa = Math.max(0, 3 - app.mhsLoginAttempts);
    toast(`${message} Sisa percobaan: ${sisa}`, true);
    if (sisa === 0) {
      app.mhsLoginAttempts = 0;
      showView("home");
    }
  }

  async function handleLoginMahasiswa(e) {
    e.preventDefault();
    const nim = $("input-mhs-nim").value.trim();
    const pin = $("input-mhs-pin").value.trim();

    if (app.liveServer) {
      try {
        const res = await apiRequest("POST", "/api/mahasiswa/login", { nim, pin });
        app.authToken = res.token || null;
      } catch (err) {
        gagalLoginMahasiswa(err.message);
        return;
      }
    } else {
      const mahasiswa = app.state.pembayaran.find((item) => item.nim === nim);
      let pinTersimpan;
      try {
        pinTersimpan = getLocalMahasiswaPin(nim);
      } catch (err) {
        toast(err.message, true);
        return;
      }
      if (!mahasiswa || pin !== pinTersimpan) {
        gagalLoginMahasiswa("NIM atau PIN mahasiswa salah.");
        return;
      }
    }

    app.mhsNim = nim;
    app.mhsLoginAttempts = 0;
    app.mhsTab = "ujian";
    app.mhsTokenAttempts = 0;
    app.examSession = null;
    $("form-cek-nim").reset();
    toast("Berhasil masuk ke dashboard mahasiswa.");
    showView("mahasiswa");
  }

  async function handleGantiPinMahasiswa(e) {
    e.preventDefault();
    const pinLama = $("input-mhs-current-pin").value.trim();
    const pinBaru = $("input-mhs-new-pin").value.trim();
    const konfirmasi = $("input-mhs-confirm-pin").value.trim();

    if (pinBaru !== konfirmasi) {
      toast("Konfirmasi PIN baru tidak sama.", true);
      return;
    }
    if (pinLama === pinBaru) {
      toast("PIN baru harus berbeda dari PIN saat ini.", true);
      return;
    }

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/mahasiswa/pin", {
          nim: app.mhsNim,
          current_pin: pinLama,
          new_pin: pinBaru,
        });
      } catch (err) {
        toast(err.message, true);
        return;
      }
    } else {
      try {
        if (pinLama !== getLocalMahasiswaPin(app.mhsNim)) {
          toast("PIN saat ini tidak sesuai.", true);
          return;
        }
        if (pinDipakaiMahasiswaLain(app.mhsNim, pinBaru)) {
          toast("PIN tersebut sudah digunakan mahasiswa lain.", true);
          return;
        }
        setLocalMahasiswaPin(app.mhsNim, pinBaru);
      } catch (err) {
        toast(err.message, true);
        return;
      }
    }

    $("form-ganti-pin-mahasiswa").reset();
    toast("PIN mahasiswa berhasil diperbarui.");
  }

  async function handleLoginDosen(e) {
    e.preventDefault();
    const id_dosen = $("login-id-dosen").value.trim().toUpperCase();
    const pin = $("login-pin-dosen").value.trim();

    if (app.liveServer) {
      try {
        const res = await apiRequest("POST", "/api/dosen/login", { id_dosen, pin });
        app.authToken = res.token || null;
        app.dosenSession = res.dosen;
        app.dosenAttempts = 0;
        $("form-login-dosen").reset();
        toast(`Selamat datang, ${res.dosen.nama}.`);
        showView("dosen");
      } catch (err) {
        app.dosenAttempts += 1;
        const sisa = Math.max(0, 3 - app.dosenAttempts);
        toast(`${err.message} Sisa percobaan: ${sisa}`, true);
        if (sisa === 0) {
          app.dosenAttempts = 0;
          showView("home");
        }
      }
      return;
    }

    const found = app.state.dosen.find((d) => d.id_dosen === id_dosen && d.pin === pin);
    if (found) {
      app.dosenSession = { id_dosen: found.id_dosen, nama: found.nama };
      app.dosenAttempts = 0;
      $("form-login-dosen").reset();
      toast(`Selamat datang, ${found.nama}.`);
      showView("dosen");
    } else {
      app.dosenAttempts += 1;
      const sisa = Math.max(0, 3 - app.dosenAttempts);
      toast(`ID atau PIN salah. Sisa percobaan: ${sisa}`, true);
      if (sisa === 0) {
        app.dosenAttempts = 0;
        showView("home");
      }
    }
  }

  async function handleSaveSoal(e) {
    e.preventDefault();
    const editId = $("soal-edit-id").value;
    const jenis = $("soal-jenis").value;
    const pertanyaan = $("soal-pertanyaan").value.trim();
    const bobot = Number($("soal-bobot").value || 10);
    const opsi =
      jenis === "PG"
        ? {
            A: $("soal-opsi-a").value.trim(),
            B: $("soal-opsi-b").value.trim(),
            C: $("soal-opsi-c").value.trim(),
            D: $("soal-opsi-d").value.trim(),
          }
        : {};
    const kunci = jenis === "PG" ? $("soal-kunci-pg").value : $("soal-kunci-esai").value.trim();
    const id_dosen = app.dosenSession.id_dosen;

    if (!pertanyaan) {
      toast("Pertanyaan tidak boleh kosong.", true);
      return;
    }

    if (!Number.isInteger(bobot) || bobot < 1 || bobot > 100) {
      toast("Poin harus bilangan bulat dari 1 sampai 100. Ubah poin lalu coba lagi.", true);
      return;
    }

    if (jenis === "PG" && ["A", "B", "C", "D"].some((h) => !opsi[h])) {
      toast("Semua pilihan ganda (Opsi A, B, C, dan D) wajib diisi.", true);
      return;
    }

    if (app.liveServer) {
      try {
        if (editId) {
          await apiRequest("PUT", `/api/soal/${editId}`, { id_dosen, pertanyaan, opsi, kunci, bobot });
          toast("Soal berhasil diperbarui.");
        } else {
          await apiRequest("POST", "/api/soal", { id_dosen, jenis, pertanyaan, opsi, kunci, bobot });
          toast("Soal baru ditambahkan.");
        }
        closeSoalModal();
        renderDosen();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    if (editId) {
      const target = app.state.bank_soal.find((s) => s.id_soal === Number(editId));
      if (target) {
        target.pertanyaan = pertanyaan;
        target.opsi = opsi;
        target.kunci = kunci;
        target.bobot = bobot;
      }
      toast("Soal berhasil diperbarui.");
    } else {
      const maxId = Math.max(0, ...app.state.bank_soal.map((s) => s.id_soal), ...app.state.jawaban_esai.map((e) => e.id_soal));
      app.state.bank_soal.push({ id_soal: maxId + 1, id_dosen, jenis, pertanyaan, opsi, kunci, bobot });
      toast("Soal baru ditambahkan.");
    }
    saveLocalState();
    closeSoalModal();
    renderDosen();
  }

  async function handleHapusSoal(idSoal) {
    if (!(await tanya(`Hapus soal ${idSoal}?`))) return;
    if (app.liveServer) {
      try {
        await apiRequest("DELETE", `/api/soal/${idSoal}`, { id_dosen: app.dosenSession.id_dosen });
        toast("Soal dihapus.");
        renderDosen();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }
    app.state.bank_soal = app.state.bank_soal.filter((s) => s.id_soal !== idSoal);
    saveLocalState();
    toast("Soal dihapus.");
    renderDosen();
  }

  async function handleImporCsv(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      toast("Pilih file berformat CSV.", true);
      return;
    }

    const id_dosen = app.dosenSession.id_dosen;
    const csvText = await file.text();
    if (app.liveServer) {
      try {
        const res = await apiRequest("POST", "/api/soal/import-csv", { id_dosen, csv_text: csvText });
        const skipped = Array.isArray(res.skipped) ? res.skipped.length : 0;
        toast(`Berhasil mengimpor ${res.imported} soal${skipped ? `; ${skipped} baris dilewati` : ""}.`);
        renderDosen();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const lines = csvText.replace(/^\ufeff/, "").split(/\r?\n/).filter((line) => line.trim());
    if (lines.length < 2) {
      toast("File CSV tidak memiliki data soal.", true);
      return;
    }
    const parseRow = (line) => {
      const result = [];
      let value = "";
      let quoted = false;
      for (let i = 0; i < line.length; i += 1) {
        const char = line[i];
        if (char === '"' && quoted && line[i + 1] === '"') {
          value += '"';
          i += 1;
        } else if (char === '"') {
          quoted = !quoted;
        } else if (char === "," && !quoted) {
          result.push(value.trim());
          value = "";
        } else {
          value += char;
        }
      }
      result.push(value.trim());
      return result;
    };
    const headers = parseRow(lines[0]).map((header) => header.toLowerCase());
    const get = (row, names) => {
      for (const name of names) {
        const index = headers.indexOf(name);
        if (index >= 0) return (row[index] || "").trim();
      }
      return "";
    };
    const existing = new Set(
      app.state.bank_soal.filter((s) => s.id_dosen === id_dosen).map((s) => s.pertanyaan.toLowerCase())
    );
    let maxId = Math.max(0, ...app.state.bank_soal.map((s) => s.id_soal), ...app.state.jawaban_esai.map((e) => e.id_soal));
    let imported = 0;
    let skipped = 0;
    for (let i = 1; i < lines.length; i += 1) {
      const row = parseRow(lines[i]);
      const pertanyaan = get(row, ["pertanyaan", "question", "soal"]);
      const jenis = (get(row, ["jenis", "type"]) || "PG").toUpperCase();
      const bobot = Number(get(row, ["bobot", "weight"]) || (jenis === "ESAI" ? 20 : 10));
      if (!pertanyaan || !["PG", "ESAI"].includes(jenis) || !Number.isInteger(bobot) || bobot < 1 || bobot > 100) {
        skipped += 1;
        continue;
      }
      if (existing.has(pertanyaan.toLowerCase())) {
        skipped += 1;
        continue;
      }
      let opsi = {};
      let kunci = get(row, ["kunci", "key", "jawaban", "rubrik"]);
      if (jenis === "PG") {
        opsi = {
          A: get(row, ["opsi_a", "pilihan_a", "a"]),
          B: get(row, ["opsi_b", "pilihan_b", "b"]),
          C: get(row, ["opsi_c", "pilihan_c", "c"]),
          D: get(row, ["opsi_d", "pilihan_d", "d"]),
        };
        kunci = kunci.toUpperCase();
        if (!Object.values(opsi).every(Boolean) || !["A", "B", "C", "D"].includes(kunci)) {
          skipped += 1;
          continue;
        }
      }
      maxId += 1;
      app.state.bank_soal.push({
        id_soal: maxId,
        id_dosen,
        jenis,
        pertanyaan,
        opsi,
        kunci,
        bobot,
      });
      existing.add(pertanyaan.toLowerCase());
      imported += 1;
    }
    saveLocalState();
    toast(`Berhasil mengimpor ${imported} soal${skipped ? `; ${skipped} baris dilewati` : ""}.`);
    renderDosen();
  }

  async function handleBuatUjian(e) {
    e.preventDefault();
    const token = $("input-token-baru").value.trim().toUpperCase();
    const nama_ujian = $("input-nama-ujian").value.trim();
    const durasi_menit = Math.max(1, Number($("input-durasi-ujian").value || DEFAULT_EXAM_MINUTES));
    const waktu_mulai = $("input-waktu-mulai") ? $("input-waktu-mulai").value.trim() : "";
    const waktu_selesai = $("input-waktu-selesai") ? $("input-waktu-selesai").value.trim() : "";
    const boleh_review = $("input-boleh-review") ? $("input-boleh-review").checked : false;
    const id_dosen = app.dosenSession.id_dosen;

    if (!/^[A-Z0-9]{6,10}$/.test(token)) {
      toast("Kode ujian harus 6–10 huruf atau angka. Periksa kode, lalu masukkan kembali.", true);
      return;
    }

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/ujian", {
          token,
          id_dosen,
          nama_ujian,
          durasi_menit,
          waktu_mulai,
          waktu_selesai,
          boleh_review,
        });
        $("form-buat-ujian").reset();
        $("input-durasi-ujian").value = String(DEFAULT_EXAM_MINUTES);
        toast(`Ujian dengan kode ${token} berhasil dibuat selama ${durasi_menit} menit.`);
        renderDosen();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    if (app.state.ujian.some((u) => u.token === token)) {
      toast("Kode ujian sudah digunakan. Pilih kode lain yang belum digunakan.", true);
      return;
    }
    app.state.ujian.push({
      token,
      id_dosen,
      nama_ujian,
      status: "AKTIF",
      durasi_menit,
      waktu_mulai,
      waktu_selesai,
      boleh_review,
    });
    saveLocalState();
    $("form-buat-ujian").reset();
    $("input-durasi-ujian").value = String(DEFAULT_EXAM_MINUTES);
    toast(`Ujian dengan kode ${token} berhasil dibuat selama ${durasi_menit} menit.`);
    renderDosen();
  }

  async function handleToggleUjian(token, action = "toggle_status") {
    if (app.liveServer) {
      try {
        await apiRequest("PATCH", `/api/ujian/${encodeURIComponent(token)}`, {
          id_dosen: app.dosenSession.id_dosen,
          action,
        });
        toast(
          action === "toggle_review"
            ? `Akses pembahasan ujian ${token} diperbarui.`
            : `Status ujian ${token} diperbarui.`
        );
        renderDosen();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const u = app.state.ujian.find((item) => item.token === token);
    if (u) {
      if (action === "toggle_review") {
        u.boleh_review = !u.boleh_review;
        toast(`Pembahasan ujian ${token} ${u.boleh_review ? "dibuka" : "ditutup"}.`);
      } else {
        u.status = u.status === "AKTIF" ? "NONAKTIF" : "AKTIF";
        toast(`Status ujian ${token} menjadi ${u.status}.`);
      }
      saveLocalState();
      renderDosen();
    }
  }

  async function handleSimpanNilaiEsai(form) {
    const token = form.dataset.token;
    const nim = form.dataset.nim;
    const id_soal = Number(form.dataset.idsoal);
    const skor = Number(form.querySelector('input[type="number"]').value);
    const catatan = form.querySelector('input[type="text"]').value.trim();

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/esai/nilai", { token, nim, id_soal, skor, catatan });
        toast("Nilai esai tersimpan dan rekap diperbarui.");
        renderDosen();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const target = app.state.jawaban_esai.find(
      (e) => e.token === token && e.nim === nim && e.id_soal === id_soal
    );
    if (target) {
      target.skor = skor;
      target.catatan = catatan;
    }
    const esaiMhs = app.state.jawaban_esai.filter((e) => e.token === token && e.nim === nim);
    const rekap = app.state.rekap_nilai.find((r) => r.token === token && r.nim === nim);
    if (rekap) {
      const semuaDinilai = esaiMhs.every((e) => e.skor !== null && e.skor !== "");
      const poinEsai = esaiMhs.reduce((sum, e) => sum + (Number(e.skor) || 0), 0);
      rekap.poin_esai = poinEsai;
      rekap.nilai_akhir =
        rekap.total_bobot > 0 ? Math.min(100, Number((((rekap.poin_pg + poinEsai) / rekap.total_bobot) * 100).toFixed(2))) : 0;
      rekap.predikat = hitungPredikat(rekap.nilai_akhir);
      rekap.status_nilai = semuaDinilai ? "FINAL" : "MENUNGGU_KOREKSI";
    }
    saveLocalState();
    toast("Nilai esai tersimpan dan rekap diperbarui.");
    renderDosen();
  }

  async function handleSubmitBuktiBayar(e) {
    e.preventDefault();
    const kode_bukti = $("input-kode-bukti").value.trim();
    if (!kode_bukti) return;

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/pembayaran/bukti", { nim: app.mhsNim, kode_bukti });
        toast("Nomor bukti transfer dikirim. Tunggu pemeriksaan Admin.");
        renderMahasiswa();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const bayar = app.state.pembayaran.find((p) => p.nim === app.mhsNim);
    if (bayar && ["BELUM", "DITOLAK"].includes(bayar.status)) {
      bayar.kode_bukti = kode_bukti;
      bayar.status = "MENUNGGU";
      bayar.waktu_pengajuan = nowTimestamp();
      bayar.waktu_konfirmasi = "";
      bayar.alasan_tolak = "";
      saveLocalState();
      toast("Nomor bukti transfer dikirim. Tunggu pemeriksaan Admin.");
      renderMahasiswa();
    }
  }

  async function handleRefreshPaymentStatus() {
    if (!app.liveServer) return;
    try {
      const headers = app.authToken ? { Authorization: `Bearer ${app.authToken}` } : {};
      const response = await fetch("/api/state", { cache: "no-store", headers });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || "Status pembayaran gagal diperbarui.");
      app.state = payload;
      renderMahasiswa();
      toast("Status pembayaran diperbarui.");
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function autosaveExamSession() {
    const sess = app.examSession;
    if (!app.liveServer || !sess) return;
    const jawaban = { ...sess.jawaban };
    sess.soal.forEach((soal) => {
      if (soal.jenis === "PG" && jawaban[soal.id_soal]) {
        jawaban[soal.id_soal] = getKunciJawabanAsli(soal, jawaban[soal.id_soal]);
      }
    });
    try {
      const res = await apiRequest("POST", "/api/ujian/autosave", {
        token: sess.token,
        jawaban,
        ragu: sess.ragu,
        pelanggaran: sess.violations || 0,
      });
      if (res.expired) {
        toast("Waktu ujian di server sudah habis. Jawaban dikirim otomatis.", true);
        handleSubmitUjian(true);
      }
    } catch (_) {}
  }

  function tampilkanPeraturanUjian(token) {
    const dialog = $("exam-rules-dialog");
    const checkbox = $("exam-rules-accepted");
    const startButton = $("exam-rules-start");
    if (dialog.open) return Promise.resolve(false);

    $("exam-rules-token").textContent = token;
    checkbox.checked = false;
    startButton.disabled = true;
    dialog.returnValue = "";

    return new Promise((resolve) => {
      dialog.addEventListener(
        "close",
        () => resolve(dialog.returnValue === "mulai" && checkbox.checked),
        { once: true }
      );
      dialog.showModal();
    });
  }

  async function handleMulaiUjian(e) {
    e.preventDefault();
    const token = $("input-mhs-token").value.trim().toUpperCase();
    const bayar = app.state.pembayaran.find((p) => p.nim === app.mhsNim);
    if (!/^[A-Z0-9]{6,10}$/.test(token)) {
      toast("Kode ujian harus 6–10 huruf atau angka. Periksa dan masukkan kembali.", true);
      return;
    }
    if (!bayar || bayar.status !== "LUNAS") {
      toast("Pembayaran belum LUNAS.", true);
      return;
    }

    if (app.state.rekap_nilai.some((r) => r.token === token && r.nim === app.mhsNim)) {
      toast(`Anda sudah menyelesaikan ujian ini dengan kode ${token}. Pilih ujian lain atau lihat nilai.`, true);
      return;
    }

    const menyetujui = await tampilkanPeraturanUjian(token);
    if (!menyetujui) return;

    if (app.liveServer) {
      try {
        const res = await apiRequest("POST", "/api/ujian/mulai", { token });
        const soal = shuffleArray(res.soal).map((item) => {
          if (item.jenis !== "PG") return item;
          return { ...item, urutanOpsi: shuffleArray(["A", "B", "C", "D"]) };
        });
        const jawabanTampil = {};
        const savedMap = res.jawaban || {};
        soal.forEach((s) => {
          const val = savedMap[String(s.id_soal)];
          if (!val) return;
          if (s.jenis === "PG" && s.urutanOpsi) {
            const idx = s.urutanOpsi.indexOf(String(val).toUpperCase());
            if (idx >= 0) jawabanTampil[s.id_soal] = ["A", "B", "C", "D"][idx];
          } else {
            jawabanTampil[s.id_soal] = val;
          }
        });
        const durasiMenit = Math.max(1, Number(res.ujian.durasi_menit || DEFAULT_EXAM_MINUTES));
        const sisaDetik = Math.max(0, Number(res.sisa_detik ?? durasiMenit * 60));
        app.mhsTokenAttempts = 0;
        app.examSession = {
          token,
          namaUjian: res.ujian.nama_ujian || `Ujian (${token})`,
          durasiMenit,
          soal,
          index: 0,
          jawaban: jawabanTampil,
          ragu: res.ragu || {},
          violations: Number(res.pelanggaran || 0),
          endsAt: Date.now() + sisaDetik * 1000,
        };
        saveActiveExamSession();
        $("form-mulai-ujian").reset();
        masukFullscreen();
        startExamTimer();
        renderMahasiswa();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const ujian = app.state.ujian.find((u) => u.token === token);
    const isFallback = app.state.token_fallback.map((t) => t.toUpperCase()).includes(token);

    if (!ujian && !isFallback) {
      app.mhsTokenAttempts += 1;
      const sisa = Math.max(0, 3 - app.mhsTokenAttempts);
      toast(`Kode ujian tidak ditemukan. Periksa kembali kode dari dosen. Percobaan tersisa: ${sisa}`, true);
      if (sisa === 0) {
        app.mhsTokenAttempts = 0;
        app.mhsNim = null;
        showView("home");
      }
      return;
    }

    if (ujian && ujian.status !== "AKTIF") {
      toast(`Ujian ${ujian.nama_ujian} sedang NONAKTIF.`, true);
      return;
    }

    const soalMentah = ujian
      ? app.state.bank_soal.filter((s) => s.id_dosen === ujian.id_dosen)
      : [...app.state.bank_soal];

    if (soalMentah.length === 0) {
      toast("Bank soal untuk ujian ini masih kosong.", true);
      return;
    }

    const soal = shuffleArray(soalMentah).map((item) => ({
      ...item,
      ...(item.jenis === "PG" ? { urutanOpsi: shuffleArray(["A", "B", "C", "D"]) } : {}),
    }));

    const durasiMenit = ujian
      ? Math.max(1, Number(ujian.durasi_menit || DEFAULT_EXAM_MINUTES))
      : DEFAULT_EXAM_MINUTES;

    app.mhsTokenAttempts = 0;
    app.examSession = {
      token,
      namaUjian: ujian ? ujian.nama_ujian : `Ujian Latihan (${token})`,
      durasiMenit,
      soal,
      index: 0,
      jawaban: {},
      ragu: {},
      violations: 0,
      endsAt: Date.now() + durasiMenit * 60 * 1000,
    };
    saveActiveExamSession();
    $("form-mulai-ujian").reset();
    masukFullscreen();
    startExamTimer();
    renderMahasiswa();
  }

  async function handleSubmitUjian(autoSubmit = false) {
    const sess = app.examSession;
    if (!sess) return;
    closeExamSummaryModal();
    stopExamTimer();

    if (app.liveServer) {
      try {
        const jawaban = { ...sess.jawaban };
        sess.soal.forEach((soal) => {
          if (soal.jenis === "PG" && jawaban[soal.id_soal]) {
            jawaban[soal.id_soal] = getKunciJawabanAsli(soal, jawaban[soal.id_soal]);
          }
        });
        const res = await apiRequest("POST", "/api/ujian/submit", {
          nim: app.mhsNim,
          token: sess.token,
          jawaban,
        });
        clearActiveExamSession();
        app.examSession = null;
        toast(
          res.rekap.status_nilai === "FINAL"
            ? `Ujian selesai! Nilai akhir: ${res.rekap.nilai_akhir}.`
            : "Jawaban terkirim. Nilai akhir akan tampil setelah koreksi esai."
        );
        renderMahasiswa();
      } catch (err) {
        if (app.examSession && Date.now() < app.examSession.endsAt) {
          startExamTimer();
        }
        toast(err.message, true);
      }
      return;
    }

    const bayar = app.state.pembayaran.find((p) => p.nim === app.mhsNim);
    let poinPg = 0;
    let totalBobot = 0;
    let adaEsai = false;

    sess.soal.forEach((soal) => {
      const bobot = Number(soal.bobot || 10);
      totalBobot += bobot;
      const jawabanTampil = String(sess.jawaban[soal.id_soal] || "").trim();
      if (soal.jenis === "PG") {
        const jawab = getKunciJawabanAsli(soal, jawabanTampil);
        if (jawab.toUpperCase() === soal.kunci.toUpperCase()) {
          poinPg += bobot;
        }
      } else {
        adaEsai = true;
        const jawab = jawabanTampil;
        app.state.jawaban_esai.push({
          token: sess.token,
          nim: app.mhsNim,
          id_soal: soal.id_soal,
          bobot,
          jawaban: jawab,
          skor: null,
          catatan: "",
        });
      }
    });

    const nilaiAkhir = totalBobot > 0 ? Number(((poinPg / totalBobot) * 100).toFixed(2)) : 0;
    const statusNilai = adaEsai ? "MENUNGGU_KOREKSI" : "FINAL";
    app.state.rekap_nilai.push({
      token: sess.token,
      nim: app.mhsNim,
      nama: bayar ? bayar.nama : "-",
      poin_pg: poinPg,
      poin_esai: 0,
      total_bobot: totalBobot,
      nilai_akhir: nilaiAkhir,
      predikat: hitungPredikat(nilaiAkhir),
      status_nilai: statusNilai,
      waktu_selesai: nowTimestamp(),
    });
    saveLocalState();
    clearActiveExamSession();
    app.examSession = null;
    toast(
      statusNilai === "FINAL"
        ? `Ujian selesai! Nilai akhir: ${nilaiAkhir}.`
        : "Jawaban terkirim. Nilai akhir akan tampil setelah koreksi esai."
    );
    renderMahasiswa();
  }

  async function handleKonfirmasiBayar(nim) {
    const item = app.state.pembayaran.find((p) => p.nim === nim);
    if (!item || item.status !== "MENUNGGU" || !item.kode_bukti) return;

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/pembayaran/konfirmasi", { nim });
        toast(`Pembayaran ${item.nama} dikonfirmasi LUNAS.`);
        renderAdmin();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    item.status = "LUNAS";
    item.waktu_konfirmasi = nowTimestamp();
    saveLocalState();
    toast(`Pembayaran ${item.nama} dikonfirmasi LUNAS.`);
    renderAdmin();
  }

  async function handleTolakBayar(nim) {
    const item = app.state.pembayaran.find((p) => p.nim === nim);
    if (!item || item.status !== "MENUNGGU") return;
    const alasan = await tanya(
      `Masukkan alasan penolakan bukti ${item.kode_bukti || "-"} milik ${item.nama}:`,
      true
    );
    const alasan_tolak = String(alasan || "").trim();
    if (!alasan_tolak) {
      toast("Alasan penolakan wajib diisi.", true);
      return;
    }

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/pembayaran/keputusan", {
          nim,
          status: "DITOLAK",
          alasan_tolak,
        });
        toast(`Pengajuan pembayaran ${item.nama} ditolak. Mahasiswa dapat mengirim ulang.`);
        renderAdmin();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    item.status = "DITOLAK";
    item.waktu_konfirmasi = nowTimestamp();
    item.alasan_tolak = alasan_tolak;
    saveLocalState();
    toast(`Pengajuan pembayaran ${item.nama} ditolak. Mahasiswa dapat mengirim ulang.`);
    renderAdmin();
  }

  async function handleResetUjian(nim, token) {
    const konfirmasi = await tanya(
      `Hapus hasil dan jawaban esai mahasiswa ${nim} untuk ujian ${token}? Mahasiswa dapat mengulang ujian ini.`
    );
    if (!konfirmasi) return;

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/admin/ujian/reset", {
          nim,
          token,
          admin_pin: app.adminPinInput || ADMIN_PIN,
        });
        toast(`Hasil ujian ${token} untuk NIM ${nim} direset.`);
        renderAdmin();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const adaRekap = app.state.rekap_nilai.some((r) => r.nim === nim && r.token === token);
    if (!adaRekap) {
      toast("Hasil ujian mahasiswa tidak ditemukan.", true);
      return;
    }
    app.state.rekap_nilai = app.state.rekap_nilai.filter((r) => !(r.nim === nim && r.token === token));
    app.state.jawaban_esai = app.state.jawaban_esai.filter((e) => !(e.nim === nim && e.token === token));
    saveLocalState();
    toast(`Hasil ujian ${token} untuk NIM ${nim} direset.`);
    renderAdmin();
  }

  async function handleOpenReview(token) {
    if (!app.liveServer) {
      toast("Pembahasan detail tersedia saat terhubung ke server.", true);
      return;
    }
    try {
      const res = await apiRequest("GET", `/api/mahasiswa/review?token=${encodeURIComponent(token)}`);
      $("modal-review-title").textContent = `Pembahasan: ${res.nama_ujian || token}`;
      const statusNilai = res.rekap.status_nilai === "FINAL"
        ? "Nilai sudah keluar"
        : res.rekap.status_nilai === "MENUNGGU_KOREKSI"
          ? "Sedang diperiksa dosen"
          : res.rekap.status_nilai;
      $("modal-review-subtitle").textContent = `Nilai akhir: ${Number(res.rekap.nilai_akhir).toFixed(2)} (${res.rekap.predikat}) — ${statusNilai}`;
      $("modal-review-body").innerHTML = res.items
        .map((item, idx) => {
          const jwb = String(item.jawaban_mahasiswa || "").trim();
          const isPg = item.jenis === "PG";
          const benar = isPg && jwb.toUpperCase() === String(item.kunci || "").toUpperCase();
          return `
            <article class="soal-item">
              <div class="soal-item-head">
                <div class="soal-meta">
                  <span class="badge badge-gold">No. ${idx + 1} (${escapeHtml(item.jenis)})</span>
                  ${
                    isPg
                      ? badgeStatus(benar ? "FINAL" : "DITOLAK").replace(benar ? "FINAL" : "DITOLAK", benar ? "BENAR" : "SALAH")
                      : `<span class="badge badge-gold">Skor: ${item.skor_esai ?? "Belum dinilai"} / ${item.bobot}</span>`
                  }
                </div>
                <span class="card-subtitle">Poin: ${item.bobot}</span>
              </div>
              <p class="soal-question">${escapeHtml(item.pertanyaan)}</p>
              <p class="card-subtitle"><strong>Jawaban Anda:</strong> ${escapeHtml(jwb || "—")}</p>
              ${
                isPg
                  ? `<p class="card-subtitle"><strong>Kunci Jawaban:</strong> ${escapeHtml(item.kunci)} (${escapeHtml((item.opsi || {})[item.kunci] || "")})</p>`
                  : item.catatan_dosen
                    ? `<p class="card-subtitle"><strong>Catatan Dosen:</strong> ${escapeHtml(item.catatan_dosen)}</p>`
                    : ""
              }
            </article>
          `;
        })
        .join("");
      $("modal-review-ujian").classList.remove("hidden");
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function handleGantiPinAdmin(e) {
    e.preventDefault();
    const inline = e.currentTarget.id === "form-ganti-pin-admin-inline";
    const currentInput = $(inline ? "admin-pin-lama-inline" : "admin-pin-lama");
    const newInput = $(inline ? "admin-pin-baru-inline" : "admin-pin-baru");
    const current_pin = currentInput.value.trim();
    const new_pin = newInput.value.trim();
    if (!app.liveServer) {
      toast("Ubah PIN Admin hanya tersedia saat terhubung ke server.", true);
      return;
    }
    try {
      await apiRequest("POST", "/api/admin/pin", { current_pin, new_pin });
      app.adminPinInput = new_pin;
      e.currentTarget.reset();
      toast("PIN Admin berhasil diperbarui.");
    } catch (err) {
      toast(err.message, true);
    }
  }

  function resetFormTagihan() {
    $("form-tambah-tagihan").reset();
    $("admin-bayar-nominal").value = "50000";
    $("admin-bayar-nim").readOnly = false;
    $("admin-tagihan-form-title").textContent = "Tambah Tagihan Mahasiswa";
    $("btn-simpan-tagihan").textContent = "+ Tambah Tagihan";
    $("btn-batal-edit-tagihan").classList.add("hidden");
    app.editingPaymentNim = null;
  }

  function mulaiEditTagihan(nim) {
    const item = app.state.pembayaran.find((p) => p.nim === nim);
    if (!item || !["BELUM", "DITOLAK"].includes(item.status)) {
      toast("Tagihan ini tidak dapat diubah pada status sekarang.", true);
      return;
    }
    app.editingPaymentNim = nim;
    $("admin-bayar-nim").value = item.nim;
    $("admin-bayar-nim").readOnly = true;
    $("admin-bayar-nama").value = item.nama;
    $("admin-bayar-nominal").value = item.nominal;
    $("admin-bayar-instruksi").value = item.instruksi_pembayaran || "";
    $("admin-tagihan-form-title").textContent = `Ubah Tagihan ${nim}`;
    $("btn-simpan-tagihan").textContent = "Simpan Perubahan";
    $("btn-batal-edit-tagihan").classList.remove("hidden");
    $("form-tambah-tagihan").scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function handleBatalkanTagihan(nim) {
    const item = app.state.pembayaran.find((p) => p.nim === nim);
    if (!item || item.status !== "BELUM" || item.kode_bukti) {
      toast("Tagihan hanya dapat dibatalkan sebelum mahasiswa mengajukan pembayaran.", true);
      return;
    }
    const yakin = await tanya(`Batalkan tagihan ${item.nama} (${nim})? Mahasiswa tidak akan dapat masuk dengan NIM ini.`);
    if (!yakin) return;

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/pembayaran/batal", { nim });
        if (app.editingPaymentNim === nim) resetFormTagihan();
        toast(`Tagihan ${nim} dibatalkan.`);
        renderAdmin();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    app.state.pembayaran = app.state.pembayaran.filter((p) => p.nim !== nim);
    saveLocalState();
    if (app.editingPaymentNim === nim) resetFormTagihan();
    toast(`Tagihan ${nim} dibatalkan.`);
    renderAdmin();
  }

  function simpanPenghapusanMahasiswaLokal(nim) {
    const previousStorage = {
      state: localStorage.getItem(STORAGE_KEY),
      pins: localStorage.getItem(MAHASISWA_PIN_STORAGE_KEY),
      exam: localStorage.getItem(EXAM_SESSION_KEY),
    };
    const pins = loadLocalMahasiswaPins();
    delete pins[nim];
    const nextState = structuredClone(app.state);
    for (const key of ["pembayaran", "jawaban_esai", "rekap_nilai"]) {
      if (Array.isArray(nextState[key])) {
        nextState[key] = nextState[key].filter((item) => item.nim !== nim);
      }
    }

    let removeActiveExam = false;
    if (previousStorage.exam) {
      try {
        removeActiveExam = JSON.parse(previousStorage.exam).nim === nim;
      } catch {
        throw new Error("Sesi ujian tersimpan tidak dapat dibaca; akun belum dihapus.");
      }
    }

    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(nextState));
      localStorage.setItem(MAHASISWA_PIN_STORAGE_KEY, JSON.stringify(pins));
      if (removeActiveExam) localStorage.removeItem(EXAM_SESSION_KEY);
      app.state = nextState;
    } catch {
      let restoreFailed = false;
      for (const [key, value] of [
        [STORAGE_KEY, previousStorage.state],
        [MAHASISWA_PIN_STORAGE_KEY, previousStorage.pins],
        [EXAM_SESSION_KEY, previousStorage.exam],
      ]) {
        try {
          if (value === null) localStorage.removeItem(key);
          else localStorage.setItem(key, value);
        } catch {
          restoreFailed = true;
        }
      }
      throw new Error(
        restoreFailed
          ? "Penghapusan gagal dan data browser tidak bisa dipulihkan seluruhnya. Muat ulang halaman dan periksa penyimpanan."
          : "Akun mahasiswa gagal dihapus; data sebelumnya telah dipulihkan."
      );
    }
  }

  async function handleHapusAkunMahasiswa(nim) {
    const mahasiswa = app.state.pembayaran.find((item) => item.nim === nim);
    if (!mahasiswa) {
      toast("Akun mahasiswa tidak ditemukan. Muat ulang dashboard Admin.", true);
      return;
    }
    const yakin = await tanya(
      `Hapus akun ${mahasiswa.nama} (${nim}) secara permanen? Tagihan, PIN, sesi ujian, jawaban esai, dan seluruh nilai mahasiswa ini akan ikut dihapus.`
    );
    if (!yakin) return;

    try {
      if (app.liveServer) {
        await apiRequest("DELETE", `/api/admin/mahasiswa/${encodeURIComponent(nim)}`);
      } else {
        simpanPenghapusanMahasiswaLokal(nim);
      }
      if (app.editingPaymentNim === nim) resetFormTagihan();
      toast(`Akun mahasiswa ${nim} dan seluruh data terkait berhasil dihapus.`);
      renderAdmin();
    } catch (err) {
      toast(err.message || "Akun mahasiswa gagal dihapus. Coba lagi.", true);
    }
  }

  async function handleTambahTagihan(e) {
    e.preventDefault();
    const nim = $("admin-bayar-nim").value.trim();
    const nama = $("admin-bayar-nama").value.trim();
    const nominalValue = Number($("admin-bayar-nominal").value);
    const instruksi_pembayaran = $("admin-bayar-instruksi").value.trim();
    const editingNim = app.editingPaymentNim;

    if (!/^[0-9]{10}$/.test(nim)) {
      toast("NIM harus terdiri dari tepat 10 angka.", true);
      return;
    }
    if (!nama || !instruksi_pembayaran) {
      toast("Nama dan instruksi pembayaran wajib diisi.", true);
      return;
    }
    if (!Number.isSafeInteger(nominalValue) || nominalValue <= 0) {
      toast("Nominal harus berupa bilangan bulat lebih besar dari 0.", true);
      return;
    }
    const nominal = String(nominalValue);

    if (editingNim) {
      if (nim !== editingNim) {
        toast("NIM tagihan yang sedang diubah tidak boleh diganti.", true);
        return;
      }
      if (app.liveServer) {
        try {
          await apiRequest("POST", "/api/pembayaran/ubah", {
            nim,
            nama,
            nominal,
            instruksi_pembayaran,
          });
        } catch (err) {
          toast(err.message, true);
          return;
        }
      } else {
        const item = app.state.pembayaran.find((p) => p.nim === nim);
        if (!item || !["BELUM", "DITOLAK"].includes(item.status)) {
          toast("Tagihan ini tidak dapat diubah pada status sekarang.", true);
          return;
        }
        item.nama = nama;
        item.nominal = nominal;
        item.instruksi_pembayaran = instruksi_pembayaran;
        saveLocalState();
      }
      resetFormTagihan();
      toast(`Tagihan ${nim} berhasil diperbarui.`);
      renderAdmin();
      return;
    }

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/pembayaran", { nim, nama, nominal, instruksi_pembayaran });
      } catch (err) {
        toast(err.message, true);
        return;
      }
    } else {
      if (app.state.pembayaran.some((p) => p.nim === nim)) {
        toast("NIM sudah terdaftar.", true);
        return;
      }
      app.state.pembayaran.push({
        nim,
        nama,
        nominal,
        instruksi_pembayaran,
        kode_bukti: "",
        status: "BELUM",
        waktu_pengajuan: "",
        waktu_konfirmasi: "",
        alasan_tolak: "",
      });
      saveLocalState();
    }
    resetFormTagihan();
    toast(`Tagihan untuk ${nama} ditambahkan.`);
    renderAdmin();
  }

  async function handleTambahDosen(e) {
    e.preventDefault();
    const id_dosen = $("admin-dosen-id").value.trim().toUpperCase();
    const nama = $("admin-dosen-nama").value.trim();
    const pin = $("admin-dosen-pin").value.trim();

    if (app.liveServer) {
      try {
        await apiRequest("POST", "/api/admin/dosen", { id_dosen, nama, pin });
        $("form-tambah-dosen").reset();
        toast(`Akun dosen ${nama} (${id_dosen}) ditambahkan.`);
        renderAdmin();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    if (app.state.dosen.some((d) => d.id_dosen === id_dosen)) {
      toast("ID dosen sudah terdaftar.", true);
      return;
    }
    app.state.dosen.push({ id_dosen, nama, pin });
    saveLocalState();
    $("form-tambah-dosen").reset();
    toast(`Akun dosen ${nama} (${id_dosen}) ditambahkan.`);
    renderAdmin();
  }

  function applyTheme(theme) {
    const isDark = theme === "dark";
    if (isDark) {
      document.documentElement.setAttribute("data-theme", "dark");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    const btn = $("btn-toggle-theme");
    if (btn) {
      btn.textContent = isDark ? "Mode Terang" : "Mode Gelap";
      btn.setAttribute("aria-pressed", String(isDark));
    }
  }

  function initTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem(THEME_KEY);
    } catch (_) {}
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(saved || (prefersDark ? "dark" : "light"));
  }

  function toggleTheme() {
    const currentDark = document.documentElement.getAttribute("data-theme") === "dark";
    const nextTheme = currentDark ? "light" : "dark";
    try {
      localStorage.setItem(THEME_KEY, nextTheme);
    } catch (_) {}
    applyTheme(nextTheme);
  }

  // ===== PENDAFTARAN EVENT =====
  function bindEvents() {
    $("exam-question-nav").open = window.innerWidth > 820;
    $("btn-toggle-theme").addEventListener("click", toggleTheme);
    $("btn-brand-home").addEventListener("click", () => showView("home"));
    $("btn-back-home").addEventListener("click", () => showView("home"));

    document.querySelectorAll(
      "#view-dosen-login .login-uppercase, #view-mahasiswa-login .login-uppercase, #view-admin-login .login-uppercase"
    ).forEach((input) => {
      input.addEventListener("input", () => {
        input.value = input.value.toUpperCase();
      });
    });

    // Dosen
    $("form-login-dosen").addEventListener("submit", handleLoginDosen);
    document.querySelectorAll("[data-fill-dosen-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.fillDosenId;
        const pin = btn.dataset.fillDosenPin;
        const nama = btn.dataset.fillDosenNama || id;
        $("login-id-dosen").value = id;
        $("login-pin-dosen").value = pin;
        toast(`ID & PIN ${id} (${nama}) terisi.`);
        const submitBtn = $("form-login-dosen").querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.focus();
      });
    });
    $("btn-dosen-logout").addEventListener("click", async () => {
      await logoutBackendSession();
      app.dosenSession = null;
      showView("home");
    });
    if ($("btn-dosen-mobile-logout")) {
      $("btn-dosen-mobile-logout").addEventListener("click", () => $("btn-dosen-logout").click());
    }

    document.querySelectorAll("#dosen-tabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => setDosenTab(btn.dataset.dosenTab));
    });

    $("search-soal").addEventListener("input", renderDosen);
    $("filter-jenis-soal").addEventListener("change", renderDosen);
    $("filter-esai-status").addEventListener("change", renderDosen);
    $("btn-tambah-soal").addEventListener("click", () => openSoalModal(null));
    $("btn-impor-csv").addEventListener("click", () => $("input-impor-csv").click());
    $("input-impor-csv").addEventListener("change", async (event) => {
      await handleImporCsv(event.target.files[0]);
      event.target.value = "";
    });
    $("form-buat-ujian").addEventListener("submit", handleBuatUjian);

    $("dosen-soal-list").addEventListener("click", (e) => {
      const editBtn = e.target.closest("[data-edit-soal]");
      if (editBtn) {
        const idSoal = Number(editBtn.dataset.editSoal);
        const soal = app.state.bank_soal.find((s) => s.id_soal === idSoal);
        if (soal) openSoalModal(soal);
        return;
      }
      const delBtn = e.target.closest("[data-hapus-soal]");
      if (delBtn) {
        handleHapusSoal(Number(delBtn.dataset.hapusSoal));
      }
    });

    $("dosen-ujian-table").addEventListener("click", (e) => {
      const toggleBtn = e.target.closest("[data-toggle-ujian]");
      if (toggleBtn) handleToggleUjian(toggleBtn.dataset.toggleUjian, "toggle_status");
      const reviewBtn = e.target.closest("[data-toggle-review]");
      if (reviewBtn) handleToggleUjian(reviewBtn.dataset.toggleReview, "toggle_review");
    });

    $("dosen-esai-list").addEventListener("submit", (e) => {
      if (e.target.classList.contains("form-nilai-esai")) {
        e.preventDefault();
        handleSimpanNilaiEsai(e.target);
      }
    });

    // Modal Soal
    $("soal-jenis").addEventListener("change", syncModalSoalFields);
    $("btn-close-modal-soal").addEventListener("click", closeSoalModal);
    $("btn-cancel-modal-soal").addEventListener("click", closeSoalModal);
    $("form-soal").addEventListener("submit", handleSaveSoal);

    // Ekspor CSV Dosen & Admin
    $("btn-export-dosen-rekap").addEventListener("click", () => {
      if (!app.dosenSession) return;
      const tokenSet = new Set(
        app.state.ujian.filter((u) => u.id_dosen === app.dosenSession.id_dosen).map((u) => u.token)
      );
      const rows = app.state.rekap_nilai.filter((r) => tokenSet.has(r.token));
      downloadRekapCsv(rows, `rekap_nilai_${app.dosenSession.id_dosen}.csv`);
    });
    $("btn-export-admin-rekap").addEventListener("click", () => {
      downloadRekapCsv(app.state.rekap_nilai, "rekap_nilai_global.csv");
    });

    // Modal Ringkasan Ujian
    $("btn-close-modal-summary").addEventListener("click", closeExamSummaryModal);
    $("btn-cancel-modal-summary").addEventListener("click", closeExamSummaryModal);
    $("btn-confirm-submit-exam").addEventListener("click", () => handleSubmitUjian(true));
    $("exam-summary-grid").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-summary-goto]");
      if (btn && app.examSession) {
        app.examSession.index = Number(btn.dataset.summaryGoto);
        saveActiveExamSession();
        closeExamSummaryModal();
        renderExamWorkspace();
      }
    });

    // Mahasiswa
    $("btn-refresh-pembayaran").addEventListener("click", handleRefreshPaymentStatus);
    $("btn-mhs-logout").addEventListener("click", async () => {
      if (app.examSession) return;
      stopExamTimer();
      clearActiveExamSession();
      closeExamSummaryModal();
      await logoutBackendSession();
      app.mhsNim = null;
      app.mhsLoginAttempts = 0;
      app.mhsTokenAttempts = 0;
      app.mhsTab = "ujian";
      app.examSession = null;
      $("form-cek-nim").reset();
      $("form-ganti-pin-mahasiswa").reset();
      $("form-mulai-ujian").reset();
      toast("Anda telah keluar dari akun mahasiswa.");
      showView("mahasiswa-login");
    });
    if ($("btn-mhs-mobile-logout")) {
      $("btn-mhs-mobile-logout").addEventListener("click", () => $("btn-mhs-logout").click());
    }
    $("form-cek-nim").addEventListener("submit", handleLoginMahasiswa);
    $("form-ganti-pin-mahasiswa").addEventListener("submit", handleGantiPinMahasiswa);
    document.querySelectorAll("#mhs-tabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => setMahasiswaTab(btn.dataset.mhsTab));
    });
    document.querySelectorAll("[data-fill-mhs-login]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("input-mhs-nim").value = btn.dataset.mhsNim;
        $("input-mhs-pin").value = btn.dataset.mhsPin;
        toast(`Pintasan akun ${btn.dataset.mhsNama || btn.dataset.mhsNim} terisi.`);
        $("input-mhs-pin").focus();
      });
    });
    document.querySelectorAll("[data-fill-mhs-token]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const token = btn.dataset.fillMhsToken;
        $("input-mhs-token").value = token;
        toast(`Kode ujian ${token} terisi.`);
        const submitBtn = $("form-mulai-ujian").querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.focus();
      });
    });
    $("form-mulai-ujian").addEventListener("submit", handleMulaiUjian);
    $("exam-rules-accepted").addEventListener("change", (e) => {
      $("exam-rules-start").disabled = !e.target.checked;
    });

    $("exam-nav-pills").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-exam-goto]");
      if (btn && app.examSession) {
        app.examSession.index = Number(btn.dataset.examGoto);
        saveActiveExamSession();
        renderExamWorkspace();
      }
    });

    $("exam-question-stage").addEventListener("click", (e) => {
      const opt = e.target.closest("[data-select-pg]");
      if (opt && app.examSession) {
        const soal = app.examSession.soal[app.examSession.index];
        app.examSession.jawaban[soal.id_soal] = opt.dataset.selectPg;
        saveActiveExamSession();
        renderExamWorkspace();
      }
    });

    $("btn-exam-prev").addEventListener("click", () => {
      if (app.examSession && app.examSession.index > 0) {
        app.examSession.index -= 1;
        saveActiveExamSession();
        renderExamWorkspace();
      }
    });

    $("btn-exam-doubt").addEventListener("click", () => {
      if (!app.examSession) return;
      const soal = app.examSession.soal[app.examSession.index];
      app.examSession.ragu[soal.id_soal] = !app.examSession.ragu[soal.id_soal];
      saveActiveExamSession();
      renderExamWorkspace();
    });

    $("btn-exam-next").addEventListener("click", () => {
      if (app.examSession && app.examSession.index < app.examSession.soal.length - 1) {
        app.examSession.index += 1;
        saveActiveExamSession();
        renderExamWorkspace();
      }
    });

    $("btn-exam-submit").addEventListener("click", openExamSummaryModal);

    document.addEventListener("fullscreenchange", () => {
      if (!app.examSession) return;
      if (!document.fullscreenElement) recordExamViolation();
      syncExamLock();
    });

    // Deteksi pindah tab / keluar halaman saat ujian berlangsung
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        recordExamViolation();
      }
    });
    window.addEventListener("blur", () => {
      recordExamViolation();
    });
    window.addEventListener("beforeunload", () => {
      if (app.examSession) {
        saveActiveExamSession();
      }
    });

    $("mhs-nilai-table").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-review-token]");
      if (btn) handleOpenReview(btn.dataset.reviewToken);
    });
    if ($("btn-close-modal-review")) {
      $("btn-close-modal-review").addEventListener("click", () => {
        $("modal-review-ujian").classList.add("hidden");
      });
    }

    // Admin
    const fillAdminBtn = $("btn-fill-admin-pin");
    if (fillAdminBtn) {
      fillAdminBtn.addEventListener("click", () => {
        $("login-id-admin").value = ADMIN_ID;
        $("login-pin-admin").value = ADMIN_PIN;
        toast("ID dan PIN Admin terisi.");
        const submitBtn = $("form-login-admin").querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.focus();
      });
    }
    $("form-login-admin").addEventListener("submit", async (e) => {
      e.preventDefault();
      const id_admin = $("login-id-admin").value.trim().toUpperCase();
      const pin = $("login-pin-admin").value.trim();
      if (app.liveServer) {
        try {
          const res = await apiRequest("POST", "/api/admin/login", { id_admin, pin });
          app.authToken = res.token || null;
          app.adminAuthenticated = true;
          app.adminPinInput = pin;
          app.adminAttempts = 0;
          $("form-login-admin").reset();
          toast("Selamat datang di Panel Admin.");
          showView("admin");
        } catch (err) {
          app.adminAttempts += 1;
          const sisa = Math.max(0, 3 - app.adminAttempts);
          toast(`${err.message} Sisa percobaan: ${sisa}`, true);
          if (sisa === 0) {
            app.adminAttempts = 0;
            $("form-login-admin").reset();
            showView("home");
          }
        }
        return;
      }

      if (id_admin === ADMIN_ID && pin === ADMIN_PIN) {
        app.adminAuthenticated = true;
        app.adminAttempts = 0;
        $("form-login-admin").reset();
        toast("Selamat datang di Panel Admin.");
        showView("admin");
      } else {
        app.adminAttempts += 1;
        const sisa = Math.max(0, 3 - app.adminAttempts);
        toast(`ID Admin atau PIN Admin salah. Sisa percobaan: ${sisa}`, true);
        if (sisa === 0) {
          app.adminAttempts = 0;
          $("form-login-admin").reset();
          showView("home");
        }
      }
    });
    $("btn-admin-logout").addEventListener("click", async () => {
      await logoutBackendSession();
      app.adminAuthenticated = false;
      app.adminPinInput = "";
      app.adminAttempts = 0;
      $("form-login-admin").reset();
      toast("Anda telah keluar dari Panel Admin.");
      showView("home");
    });
    if ($("btn-admin-mobile-logout")) {
      $("btn-admin-mobile-logout").addEventListener("click", () => $("btn-admin-logout").click());
    }
    if ($("form-ganti-pin-admin")) {
      $("form-ganti-pin-admin").addEventListener("submit", handleGantiPinAdmin);
    }
    if ($("form-ganti-pin-admin-inline")) {
      $("form-ganti-pin-admin-inline").addEventListener("submit", handleGantiPinAdmin);
    }
    document.querySelectorAll("#admin-tabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => setAdminTab(btn.dataset.adminTab));
    });
    $("form-tambah-tagihan").addEventListener("submit", handleTambahTagihan);
    $("btn-batal-edit-tagihan").addEventListener("click", resetFormTagihan);
    $("form-tambah-dosen").addEventListener("submit", handleTambahDosen);
    $("admin-verifikasi-table").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-konfirmasi-bayar]");
      if (btn) handleKonfirmasiBayar(btn.dataset.konfirmasiBayar);
      const rejectBtn = e.target.closest("[data-tolak-bayar]");
      if (rejectBtn) handleTolakBayar(rejectBtn.dataset.tolakBayar);
    });
    $("admin-pembayaran-table").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-konfirmasi-bayar]");
      if (btn) handleKonfirmasiBayar(btn.dataset.konfirmasiBayar);
      const rejectBtn = e.target.closest("[data-tolak-bayar]");
      if (rejectBtn) handleTolakBayar(rejectBtn.dataset.tolakBayar);
      const editBtn = e.target.closest("[data-edit-tagihan]");
      if (editBtn) mulaiEditTagihan(editBtn.dataset.editTagihan);
      const cancelBtn = e.target.closest("[data-batal-tagihan]");
      if (cancelBtn) handleBatalkanTagihan(cancelBtn.dataset.batalTagihan);
      const deleteAccountBtn = e.target.closest("[data-hapus-mahasiswa]");
      if (deleteAccountBtn) handleHapusAkunMahasiswa(deleteAccountBtn.dataset.hapusMahasiswa);
    });
    if ($("admin-verifikasi-inline-table")) {
      $("admin-verifikasi-inline-table").addEventListener("click", (e) => {
        const btn = e.target.closest("[data-konfirmasi-bayar]");
        if (btn) handleKonfirmasiBayar(btn.dataset.konfirmasiBayar);
        const rejectBtn = e.target.closest("[data-tolak-bayar]");
        if (rejectBtn) handleTolakBayar(rejectBtn.dataset.tolakBayar);
      });
    }
    $("admin-rekap-table").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-reset-rekap-nim]");
      if (btn) {
        handleResetUjian(btn.dataset.resetRekapNim, btn.dataset.resetRekapToken);
      }
    });
  }

  initTheme();
  bindEvents();
  initData();
})();