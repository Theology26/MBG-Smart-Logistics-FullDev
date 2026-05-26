# MBG Smart Logistics

### Platform logistik multi-tenant berbasis AI untuk optimasi kesegaran makanan (MBG)

**MBG Smart Logistics** adalah platform SaaS *B2B white-label* untuk mengelola distribusi makanan siap saji Program Makan Bergizi Gratis (MBG). Prioritas sistem: **keamanan nutrisi**, **pencegahan pembusukan**, dan orkestrasi dapur–kurir–sekolah dalam satu monorepo.

---

## Ringkasan arsitektur

```
Clients
  ├── Laravel + Vue Dashboard  (port 8000 / Vite 5173)
  └── React Native Expo        (Kurir GPS + Dapur OCR)
         │
         ▼
  Golang API (Gin)             port 8080
         │
         ├──► FastAPI AI       port 9000   (Llama Vision, Nemotron, A2C routing)
         ├──► OSRM             port 5000   (polyline geometry, East Java)
         └──► MySQL            port 3306   (mbg_smart_logistics)
```

| Komponen | Direktori | Peran |
|----------|-----------|-------|
| **Backend** | `backend-golang/` | REST API, RBAC multi-tenant, WebSocket, integrasi AI & OSRM |
| **Frontend web** | `frontend-web/` | Laravel 11 + Vue 3 + Inertia (dashboard admin) |
| **Mobile** | `mobile-app/` | Expo — Kurir (GPS batch upload), Dapur (scan nota OCR) |
| **AI** | `ai-services/` | FastAPI — vision OCR, Nemotron menu suggest, routing A2C |
| **Benchmark** | `benchmarks/`, `benchmark_suite.py` | Pengujian empiris IEEE (API, vision, routing) |
| **Dokumentasi** | `documentation/` | Diagram, akun demo, hasil benchmark |

> **Penting:** Jangan memindahkan atau mengganti nama folder layanan inti. Skrip benchmark mengasumsikan struktur monorepo ini.

---

## Fitur lengkap

### Manajemen multi-tenant (RBAC 4 peran)

| Peran | Akses |
|-------|-------|
| **admin** | Full akses semua endpoint, buat dapur baru, kelola semua data |
| **dapur** | Scan nota OCR, kelola bahan baku, buat jadwal masak, lihat kurir |
| **kurir** | Navigasi GPS, update status pengiriman, upload batch GPS |
| **guru** | Tracking kurir ke sekolahnya saja, kirim feedback menu |

Setiap query database di-scope ke `dapur_id` dari JWT — data antar tenant tidak bisa bocor.

---

### Backend API (Golang / Gin)

- **Autentikasi JWT** — login, register, token 24 jam, RBAC middleware
- **CRUD Sekolah** — 50 sekolah Malang, koordinat GPS, demand porsi, scope per dapur
- **CRUD Bahan Baku** — stok ingredient, satuan, timestamp scan, scope per dapur
- **CRUD Menu** — kategori Kering / Basah / Santan, relasi ke jadwal
- **Jadwal Masak** — buat jadwal, hitung expiration + epsilon otomatis saat `is_cooked = true`
- **Manajemen Pengiriman** — buat delivery, assign kurir, update status (pending → in_transit → delivered → failed), cancel per sekolah (libur)
- **Batch GPS Tracking** — kurir cache GPS lokal, upload bulk setiap 3 menit ke `/api/tracking/batch`
- **Riwayat Tracking** — query history GPS per kurir, filter per peran
- **OSRM Routing Geometry** — polyline encoded dari OSRM untuk peta kurir
- **Rekomendasi Menu (Gemini)** — saran menu dari stok bahan via Gemini 2.0 Flash
- **Proxy AI (NVIDIA NIM)** — forward vision scan & menu suggest ke FastAPI dengan `X-Company-ID`
- **Kalkulator Expiration** — hitung shelf-life + epsilon tanpa membuat jadwal
- **WebSocket Dashboard** — broadcast notifikasi refresh ke semua tab dashboard saat GPS baru masuk
- **Feedback Guru** — guru kirim komentar menu, dapur/admin bisa baca
- **Customized Settings (SQLite)** — tema warna, aturan AI, identitas platform, label dinamis
- **Global Settings** — key-value store untuk white-label (nama app, warna, fitur toggle)
- **Health Check** — status DB, OSRM, AI service, Gemini dalam satu endpoint

---

### AI Service (FastAPI / Python)

#### Vision Intelligence — Llama 3.2 Vision (90B) via NVIDIA NIM
- `POST /vision/analyze/` — upload foto nota belanja (JPEG/PNG), ekstrak semua item: nama bahan, kuantitas, satuan, risk level
- Preprocessing PIL: konversi ke JPEG standar, handle mode RGB, fallback graceful
- Prompt engineering khusus MBG: standar BPOM, iklim tropis Malang, target konsumen anak sekolah
- Mendukung nota tulisan tangan, struk thermal, faktur — koreksi typo otomatis (brwng → bawang)
- Header `X-Company-ID` diteruskan untuk isolasi tenant

#### Decision Intelligence — Nemotron 70B via NVIDIA NIM
- `POST /decision/suggest-menu` — saran 1 menu bergizi dari daftar bahan tersedia
- `POST /decision/calculate-epsilon` — klasifikasi menu ke Kering/Basah/Santan + skor urgensi pembusukan (0.2 / 0.5 / 0.8)
- Fallback rule-based jika NIM tidak tersedia (keyword matching: santan, sop, goreng, dll.)
- Prompt bilingual (Bahasa Indonesia), output JSON terstruktur

#### Route Optimization — A2C Inverse-Urgency Heuristic
- `POST /routing/optimize` — terima depot + daftar sekolah + kapasitas kendaraan
- Algoritma: inverse-urgency weighted scoring — sekolah dengan `time_window_minutes` kecil diprioritaskan
- Constraint: `max_time_minutes` untuk batas waktu total rute
- Output: urutan sekolah + estimasi waktu kumulatif per stop
- GPU-accelerated via PyTorch (CUDA), fallback ke CPU otomatis

#### Health & Monitoring
- `GET /health` — status GPU (nama, VRAM), PyTorch device, model yang dikonfigurasi, API key status

---

### CVRPTW Solver (Golang — backend)
Solver 3-fase untuk optimasi rute multi-kendaraan dengan time window:
- **Fase 1 — Construction:** Modified Nearest Neighbor dengan feasibility check (kapasitas + time window + deadline)
- **Fase 2 — Intra-route 2-opt:** Perbaikan urutan dalam satu rute
- **Fase 3 — Inter-route Relocate:** Pindah node antar rute untuk efisiensi total
- Input: matriks durasi/jarak dari OSRM, kapasitas kendaraan, time window per sekolah
- Output: rute per kurir, total jarak, feasibility score, unserved nodes

---

### Expiration & Epsilon Engine (Golang — rule-based)
- Kategori **Kering** → shelf-life 12 jam, ε = 0.2 (rute normal, polyline biru)
- Kategori **Basah** → shelf-life 6 jam, ε = 0.5
- Kategori **Santan** → shelf-life 4 jam, ε = 0.8 (rute urgensi, polyline merah)
- Koreksi suhu: jika >30°C → shelf-life dikurangi 20%, epsilon +0.1
- Aturan dapat diubah dinamis dari dashboard (SystemSettings → AI Rules Engine)

---

### Mobile App (React Native / Expo)

#### Mode Kurir (`TrackingScreen`)
- Peta dark mode (Google Maps) dengan polyline OSRM real-time
- **Polyline merah** jika epsilon ≥ 0.7 (urgensi tinggi / menu santan)
- **Polyline biru** untuk pengiriman normal
- Kamera animasi follow GPS (heading + pitch 45°, zoom 17)
- Marker bernomor per sekolah tujuan, sorted by epsilon score
- ETA real-time dari OSRM duration
- Bottom sheet animasi: daftar antrean horizontal, tombol MULAI / KONFIRMASI TIBA
- **GPS Batch Upload:** cache GPS setiap 10 detik ke AsyncStorage, flush ke `/api/tracking/batch` setiap 3 menit atau saat cache penuh (50 titik)
- Flush final saat screen unmount

#### Mode Dapur (`ScannerScreen`)
- **Tab Bahan & Rekomendasi:** list semua bahan dari DB, tombol rekomendasi menu AI (Nemotron), konfirmasi masakan matang → buat jadwal + deliveries otomatis
- **Tab Scan Nota OCR:** kamera live + galeri, scan nota → Llama Vision → tampil hasil, simpan bulk ke DB
- **Tab Buat Jadwal:** input nama menu, cek epsilon via Nemotron, pilih sekolah tujuan, simpan jadwal (persiapan atau matang)
- White-label: warna tombol dan toggle fitur AI dari `SettingsContext` (API `/api/settings`)

#### Mode Guru (`GuruScreen`)
- Peta Leaflet tracking kurir yang menuju sekolahnya (filter ketat per `school_id`)
- Polyline kurir → sekolah dengan warna epsilon
- Polling otomatis setiap 15 detik
- Daftar status pengiriman hari ini
- Tombol **Sekolah Libur** → cancel semua pengiriman pending/in_transit ke sekolah tersebut
- Form feedback menu untuk dapur

#### Login (`LoginScreen`)
- Auto-routing berdasarkan role: dapur → ScannerScreen, kurir → TrackingScreen, guru → GuruScreen
- Admin tidak bisa login di mobile (redirect ke web)

---

### Web Dashboard (Laravel 11 + Vue 3 + Inertia.js)

| Halaman | Fitur |
|---------|-------|
| **Summary** | Statistik (sekolah, bahan, jadwal, kurir aktif), daftar sekolah, modal buat dapur baru |
| **Map** | Peta Leaflet dark mode, marker sekolah, posisi kurir real-time, polyline epsilon-colored |
| **Schools** | CRUD sekolah, koordinat GPS, demand porsi |
| **Ingredients** | Manajemen stok bahan baku per dapur |
| **Schedules** | Jadwal masak, status masak, epsilon score, expiration time |
| **Deliveries** | Daftar pengiriman, assign kurir, update status |
| **Customization** | Tema warna (color picker), aturan AI (urgency factor + expiry hours), identitas platform |
| **SystemSettings** | Profil bisnis (nama, email, telepon, alamat), pelabelan dinamis (key-value UI labels), AI Rules Engine (slider urgency), default koordinat peta |
| **Studio** | SaaS Studio — konfigurasi white-label per klien |

---

### SaaS White-Label Studio (`saas-management-studio/`)
- Interface standalone (HTML + Tailwind CDN) untuk konfigurasi per klien
- Deploy global config ke semua tenant sekaligus
- Custom parameter adder (tambah key-value baru)
- Indikator status API real-time

---

### Benchmark Suite (Python)

| Script | Fungsi |
|--------|--------|
| `benchmark_suite.py` | Entry point — jalankan 3 benchmark sekaligus |
| `_bench_api.py` | Stabilitas API Go: 10/50/100 user × 10 trial |
| `_bench_vision.py` | Pipeline AI: Vision → DB → Nemotron → Routing |
| `_bench_routing.py` | Konsistensi routing: Greedy vs A2C, 50 sekolah, 10 trial |
| `_bench_common.py` | Config, `discover_nota_images()`, simulasi greedy/A2C |
| `inventory_accuracy_benchmark.py` | Akurasi OCR vs ground truth |
| `real_gmaps_benchmark.py` | Greedy vs A2C dengan data ORS eksternal |
| `train_a2c.py` | Training RL A2C lokal, simpan `a2c_model.pth` |

---

## Tech stack

| Layer | Teknologi |
|-------|-----------|
| **Backend** | Golang 1.21+, Gin, GORM, JWT (golang-jwt/v5), bcrypt, Gorilla WebSocket |
| **Database** | MySQL 8 (data utama), SQLite (customized settings per tenant) |
| **Frontend** | Laravel 11, Vue 3, Inertia.js, Vite, Tailwind CSS, Leaflet.js, Axios |
| **Mobile** | React Native, Expo, expo-location, expo-camera, react-native-maps |
| **AI Service** | FastAPI, PyTorch (CUDA), NVIDIA NIM API, Pillow, python-dotenv |
| **AI Models** | Llama 3.2 Vision 90B (OCR nota), Nemotron 70B (decision + epsilon), Gemini 2.0 Flash (menu web) |
| **Routing** | OSRM (Docker, data East Java / Malang), CVRPTW solver 3-fase (Go) |
| **Benchmark** | Python 3.10+, requests, matplotlib, seaborn, pandas, numpy |
| **DevOps** | Docker Compose, NVIDIA Container Toolkit (GPU passthrough) |

---

## Prasyarat

| Alat | Versi / catatan |
|------|-----------------|
| **Docker Desktop** | Untuk `osrm` dan `ai-services` |
| **Go** | 1.21+ |
| **PHP & Composer** | Laravel `frontend-web` |
| **Node.js & npm** | Vite + Expo |
| **Python 3.10+** | Benchmark suite |
| **MySQL** | Database `mbg_smart_logistics` (Laragon atau Docker) |
| **NVIDIA Container Toolkit** | Opsional; wajib jika AI di Docker memakai GPU |
| **NVIDIA_API_KEY** | Wajib untuk benchmark vision (Llama 3.2 Vision via NIM) |

**Persiapan OSRM (sekali saja):**

```powershell
.\scripts\setup_osrm.ps1
```

---

## Menjalankan seluruh layanan (`start_all.bat`)

### Prasyarat sebelum klik `start_all.bat`

Lakukan langkah ini **sebelum** menjalankan launcher, atau layanan akan gagal:

| # | Langkah | Keterangan |
|---|---------|------------|
| 1 | Nyalakan **MySQL** | Buka Laragon → klik Start, atau jalankan MySQL service lokal. Database `mbg_smart_logistics` harus sudah ada. |
| 2 | Pastikan **Docker Desktop** berjalan | OSRM dan AI service berjalan di container Docker. |
| 3 | Pastikan **data OSRM** sudah ada | Jalankan `.\scripts\setup_osrm.ps1` sekali jika `osrm-data/` masih kosong. |
| 4 | Pastikan **`backend-golang/.env`** sudah diisi | Salin dari `.env.example`, isi `DB_PASSWORD`, `NVIDIA_API_KEY`, `GEMINI_API_KEY`. |
| 5 | Pastikan **`ai-services/.env`** sudah diisi | Minimal `NVIDIA_API_KEY` harus ada. |
| 6 | Install dependensi frontend | `cd frontend-web && composer install && npm install` |
| 7 | Install dependensi mobile | `cd mobile-app && npm install` |

### Jalankan

```powershell
# Dari root repositori
.\start_all.bat
```

Skrip membuka **6 jendela CMD terpisah**:

| Jendela | Layanan | Port | Warna |
|---------|---------|------|-------|
| 1 | OSRM (Docker) | `5000` | Kuning |
| 2 | AI FastAPI (Docker) | `9000` | Magenta |
| 3 | Golang API | `8080` | Hijau |
| 4 | Laravel (`php artisan serve`) | `8000` | Biru |
| 5 | Vite dev server | `5173` | Cyan |
| 6 | Expo Metro (mobile) | default Expo | Ungu |

### Verifikasi layanan berjalan

Buka browser / curl setelah semua jendela terbuka:

```
http://localhost:8080/api/health   → {"status":200,"message":"MBG Smart Logistics API is running",...}
http://localhost:9000/health       → {"status":"healthy","service":"MBG AI Service",...}
http://localhost:5000/             → OSRM routing engine (jika data peta sudah diproses)
http://localhost:8000              → Laravel dashboard
```

### Kemungkinan masalah `start_all.bat`

| Gejala | Penyebab | Solusi |
|--------|----------|--------|
| Jendela Golang langsung tutup | MySQL belum jalan / `.env` salah | Nyalakan MySQL dulu, cek `DB_PASSWORD` di `.env` |
| Jendela AI langsung tutup | Docker tidak jalan / `NVIDIA_API_KEY` kosong | Buka Docker Desktop, isi key di `.env` |
| Jendela OSRM error `file not found` | Data OSRM belum diproses | Jalankan `.\scripts\setup_osrm.ps1` |
| Jendela Laravel error | Composer belum dijalankan | `cd frontend-web && composer install` |
| Jendela Expo error | `npm install` belum dijalankan | `cd mobile-app && npm install` |
| `docker` not found | Docker Desktop tidak di PATH | Restart PC setelah install Docker Desktop |

---

## Cara menjalankan benchmark

### Lokasi file benchmark

```
mbg-smart-logistics/
│
├── benchmark_suite.py                  ← ENTRY POINT UTAMA (jalankan dari sini)
│
└── benchmarks/
    ├── _bench_common.py                ← Konfigurasi, discover_nota_images(), simulasi
    ├── _bench_api.py                   ← Modul Benchmark 1: API Stability
    ├── _bench_vision.py                ← Modul Benchmark 2: AI Pipeline Latency
    ├── _bench_routing.py               ← Modul Benchmark 3: Routing Consistency
    │
    ├── benchmark_suite.py              ← Delegasi ke root (sama hasilnya)
    ├── api_volume_stability.py         ← Jalankan Benchmark 1 saja
    ├── routing_stress_test.py          ← Jalankan Benchmark 3 saja
    ├── routing_batch_final.py          ← Log konsol routing (tanpa chart)
    ├── inventory_accuracy_benchmark.py ← Akurasi OCR vs ground truth (standalone)
    ├── real_gmaps_benchmark.py         ← ORS Greedy vs A2C (standalone, butuh ORS key)
    ├── train_a2c.py                    ← Training RL lokal (standalone)
    │
    └── ai-services/
        └── testnota/                   ← Gambar nota uji (JANGAN DIHAPUS)
            ├── nota.jpeg
            └── nota2.png
```

**Output chart disimpan ke:**

```
documentation/benchmark_results/
├── api_stability_bench.png
├── ai_pipeline_bench.png
└── routing_consistency_bench.png
```

---

### Langkah 1 — Nyalakan layanan yang dibutuhkan

Benchmark **full suite** membutuhkan:

| Layanan | Port | Wajib? |
|---------|------|--------|
| Golang API | `8080` | **Ya** — login JWT + endpoint inventory |
| AI FastAPI | `9000` | **Ya** — vision scan, Nemotron, routing |
| MySQL | `3306` | **Ya** (via backend) |
| OSRM | `5000` | Tidak untuk suite inti |

```powershell
# Cara tercepat — jalankan semua sekaligus
.\start_all.bat

# Atau minimal (tanpa web/mobile):
docker compose up -d ai-services
cd backend-golang
go run ./cmd/server/main.go
```

Tunggu hingga kedua health check merespons 200:

```powershell
# PowerShell — cek health
Invoke-WebRequest http://localhost:8080/api/health | Select-Object StatusCode
Invoke-WebRequest http://localhost:9000/health | Select-Object StatusCode
```

---

### Langkah 2 — Install dependensi Python

Dari **root repositori** (`c:\mbg-smart-logistics`):

```powershell
pip install requests matplotlib seaborn pandas numpy
```

Untuk skrip standalone opsional:

```powershell
pip install tabulate    # inventory_accuracy_benchmark.py, real_gmaps_benchmark.py
```

---

### Langkah 3 — Set environment variables

```powershell
# Wajib untuk benchmark vision (Llama 3.2 Vision via NVIDIA NIM)
$env:NVIDIA_API_KEY = "nvapi-xxxxxxxxxxxxxxxxxxxx"

# Opsional — sesuaikan jika port berbeda
$env:MBG_API_URL      = "http://localhost:8080/api"
$env:MBG_AI_URL       = "http://localhost:9000"
$env:MBG_BENCH_EMAIL  = "admin@mbg.com"
$env:MBG_BENCH_PASSWORD = "password"
```

Semua variabel dengan nilai default tidak perlu di-set jika menggunakan konfigurasi standar.

| Variabel | Default | Keterangan |
|----------|---------|------------|
| `MBG_API_URL` | `http://localhost:8080/api` | Base URL API Go |
| `MBG_AI_URL` | `http://localhost:9000` | Base URL AI FastAPI |
| `MBG_BENCH_EMAIL` | `admin@mbg.com` | Akun login benchmark |
| `MBG_BENCH_PASSWORD` | `password` | Password akun benchmark |
| `BENCHMARK_OUTPUT_DIR` | `documentation/benchmark_results` | Folder output PNG |
| `MBG_API_SLA_MS` | `200` | Garis threshold di chart API |
| `MBG_API_TRIALS` | `10` | Iterasi per level konkurensi |
| `MBG_ROUTING_TRIALS` | `10` | Iterasi routing |
| `NVIDIA_API_KEY` | — | **Wajib** untuk vision scan |

---

### Langkah 4 — Jalankan benchmark

#### Full suite (3 benchmark sekaligus)

```powershell
# Dari root repositori
cd c:\mbg-smart-logistics
python benchmark_suite.py
```

Output di konsol:

```
============================================================
MBG SMART LOGISTICS — BENCHMARK SUITE
  API:    http://localhost:8080/api
  AI:     http://localhost:9000
  Output: ...\documentation\benchmark_results
============================================================

[BENCHMARK 1] Golang Backend API Stability
  ...
[BENCHMARK 2] Vision AI Pipeline (OCR Scan Nota)
  ...
[BENCHMARK 3] Routing Consistency — A2C vs Greedy
  ...

============================================================
All benchmarks completed.
Charts written to: ...\documentation\benchmark_results
============================================================
```

#### Benchmark per modul (satu per satu)

```powershell
# Benchmark 1 saja — API Stability
python benchmarks/api_volume_stability.py

# Benchmark 3 saja — Routing Consistency
python benchmarks/routing_stress_test.py

# Routing batch log (tanpa chart, cek koneksi AI routing)
python benchmarks/routing_batch_final.py
```

#### Skrip standalone (tidak bagian dari suite utama)

```powershell
# Akurasi OCR vs ground truth (butuh tabulate + AI service)
python benchmarks/inventory_accuracy_benchmark.py

# Greedy vs A2C dengan data ORS eksternal (butuh ORS API key di skrip)
python benchmarks/real_gmaps_benchmark.py

# Training RL A2C lokal (butuh torch, tidak perlu layanan berjalan)
python benchmarks/train_a2c.py
```

---

### Penjelasan 3 benchmark utama

#### Benchmark 1 — API Stability (`api_stability_bench.png`)

**File:** `benchmarks/_bench_api.py`
**Dijalankan oleh:** `benchmark_suite.py` → `run_api_stability_benchmark()`

Menguji stabilitas Golang backend di bawah beban konkuren.

- **Endpoint yang diuji:** `/health`, `/settings`, `/schools/`, `/ingredients/`, `/menus/`, `/deliveries/`, `/schedules/`
- **Level konkurensi:** 10, 50, 100 user simultan
- **Iterasi:** 10 trial per level (total 30 data poin)
- **Chart:** Line plot — Mean Response Time (ms) vs Trial Number, per level user
- **Garis SLA:** 200 ms (zona hijau = aman)
- **Output:** `documentation/benchmark_results/api_stability_bench.png`

#### Benchmark 2 — AI Pipeline Latency (`ai_pipeline_bench.png`)

**File:** `benchmarks/_bench_vision.py`
**Dijalankan oleh:** `benchmark_suite.py` → `run_vision_pipeline_benchmark()`

Mengukur latensi end-to-end pipeline AI dari scan nota hingga routing.

- **Gambar yang diproses:** Semua file di `ai-services/testnota/` (7 gambar) + `testnota/` root (2 gambar) — deduplikasi otomatis by filename → **7 gambar unik**
- **Persyaratan:** 100% gambar harus berhasil di-scan (gagal 1 = abort)
- **4 tahap yang diukur:**

| Tahap | Endpoint | Keterangan |
|-------|----------|------------|
| Vision Scan | `POST /vision/analyze/` (AI:9000) | Llama 3.2 Vision ekstrak bahan dari nota |
| DB Save | `GET /ingredients/` (API:8080) | Verifikasi data tersimpan di MySQL |
| Nemotron Reasoning | `POST /decision/suggest-menu` (AI:9000) | Saran menu dari bahan hasil scan |
| Routing Calc | `POST /routing/optimize` (AI:9000) | A2C routing 1 dapur × 10 sekolah |

- **Chart:** Bar chart — Latency (ms) per tahap, dengan label nilai
- **Output:** `documentation/benchmark_results/ai_pipeline_bench.png`

#### Benchmark 3 — Routing Consistency (`routing_consistency_bench.png`)

**File:** `benchmarks/_bench_routing.py`
**Dijalankan oleh:** `benchmark_suite.py` → `run_routing_consistency_benchmark()`

Membandingkan konsistensi dan latensi algoritma Greedy vs A2C.

- **Skenario:** 5 dapur (SPPG Malang) × 10 sekolah = 50 sekolah total
- **Iterasi:** 10 trial (seed deterministik per trial)
- **Greedy:** Simulasi lokal nearest-neighbor (selalu konsisten)
- **A2C:** Inverse-urgency weighted heuristic — jika AI service aktif, menggunakan `POST /routing/optimize` (API:9000); jika tidak, simulasi lokal
- **Metrik:** Latensi per dapur per trial, hash urutan rute (untuk membuktikan konsistensi)
- **Chart:** Scatter plot — Mean Processing Time (ms) vs Trial Number, Greedy vs A2C
- **Output:** `documentation/benchmark_results/routing_consistency_bench.png`
- **Laporan JSON:** `benchmarks/routing_trial_report.json`

---

### Troubleshooting benchmark

| Gejala | Penyebab | Solusi |
|--------|----------|--------|
| `AI service unreachable at .../health` | Container AI mati | `docker compose up -d ai-services` |
| `Vision FAILED: HTTP 503` | `NVIDIA_API_KEY` tidak di-set | `$env:NVIDIA_API_KEY = "nvapi-..."` |
| `empty ingredients list` | Model menolak memproses gambar | Periksa kualitas gambar; pastikan file di `ai-services/testnota/` |
| `No receipt images found` | Folder testnota kosong | Salin gambar ke `ai-services/testnota/` |
| `JWT login failed` | Backend mati atau kredensial salah | Pastikan API `:8080` jalan; seed DB dengan `admin@mbg.com` / `password` |
| Protected endpoints 401 | Login gagal | Cek `MBG_BENCH_EMAIL` / `MBG_BENCH_PASSWORD` |
| Suite berhenti di vision | Persyaratan 100% — 1 gambar gagal = abort | Perbaiki semua gambar; jangan hapus file uji |
| Routing hanya "local" | AI health check gagal | Nyalakan AI; benchmark tetap jalan dengan simulasi lokal |
| `NameError: BENCHMARKS_DIR` | Versi lama `_bench_routing.py` | Sudah diperbaiki — pastikan file terbaru |

---

## Akun demo

Daftar lengkap: [`documentation/akun_mbg.txt`](documentation/akun_mbg.txt)

**Password default semua akun:** `password`

| Peran | Contoh email | Akses |
|-------|--------------|-------|
| Superadmin | `admin@mbg.com` | Web dashboard — full tenant |
| Dapur / SPPG | `dapur1@mbg.com` … `dapur5@mbg.com` | Web / mobile dapur |
| Kurir | `kurir1@mbg.com` … `kurir5@mbg.com` | Mobile kurir (Expo) |
| Guru sekolah | `guru1@mbg.com` … `guru50@mbg.com` | Web — tracking read-only per sekolah |

Benchmark default memakai **`admin@mbg.com` / `password`**.

---

## Struktur folder

```
mbg-smart-logistics/
│
├── benchmark_suite.py              ← Entry point benchmark IEEE
├── start_all.bat                   ← Launcher Windows semua layanan
├── docker-compose.yml              ← osrm, ai-services, (backend opsional)
│
├── backend-golang/
│   ├── .env                        ← Konfigurasi lokal (salin dari .env.example)
│   ├── .env.example                ← Template konfigurasi
│   ├── cmd/server/main.go          ← Entry point server
│   └── internal/
│       ├── config/                 ← Load env vars
│       ├── database/               ← MySQL + SQLite connection
│       ├── handlers/               ← Semua HTTP handler
│       ├── middleware/             ← JWT auth, CORS, RBAC
│       ├── models/                 ← GORM models (MySQL + SQLite)
│       ├── router/                 ← Route definitions
│       ├── services/
│       │   ├── ai/                 ← Client FastAPI (vision + menu)
│       │   ├── gemini/             ← Client Gemini (menu recommender)
│       │   ├── osrm/               ← Client OSRM (polyline geometry)
│       │   ├── expiration/         ← Kalkulasi epsilon & shelf-life
│       │   └── routing/            ← CVRPTW solver (3-phase)
│       └── websocket/              ← Hub WebSocket (dashboard refresh)
│
├── frontend-web/                   ← Laravel 11 + Vue 3 + Inertia
│
├── mobile-app/
│   ├── App.js                      ← Navigation + SettingsProvider
│   ├── constants/
│   │   ├── config.js               ← API_CONFIG, TRACKING_CONFIG, STORAGE_KEYS
│   │   └── SettingsContext.js      ← SaaS white-label settings
│   └── screens/
│       ├── Auth/LoginScreen.js
│       ├── Kurir/TrackingScreen.js ← GPS batch upload + OSRM polyline
│       ├── Dapur/ScannerScreen.js  ← OCR scan + menu recommend + schedule
│       └── Guru/GuruScreen.js      ← Tracking read-only + feedback
│
├── ai-services/
│   ├── app.py                      ← FastAPI: /vision/analyze/, /decision/*, /routing/optimize
│   ├── .env                        ← NVIDIA_API_KEY (wajib)
│   ├── requirements.txt
│   └── testnota/                   ← Gambar nota uji (7 file)
│
├── benchmarks/
│   ├── _bench_common.py            ← Config, discover_nota_images(), simulasi
│   ├── _bench_api.py               ← Benchmark 1: API Stability
│   ├── _bench_vision.py            ← Benchmark 2: AI Pipeline
│   ├── _bench_routing.py           ← Benchmark 3: Routing Consistency
│   ├── benchmark_suite.py          ← Delegasi ke root
│   ├── api_volume_stability.py     ← Jalankan Benchmark 1 saja
│   ├── routing_stress_test.py      ← Jalankan Benchmark 3 saja
│   ├── routing_batch_final.py      ← Log konsol routing
│   ├── inventory_accuracy_benchmark.py
│   ├── real_gmaps_benchmark.py
│   ├── train_a2c.py
│   └── ai-services/testnota/       ← Gambar nota uji (JANGAN DIHAPUS)
│
├── documentation/
│   ├── akun_mbg.txt                ← Daftar akun demo
│   ├── benchmark_results/          ← Output PNG benchmark (auto-generated)
│   └── diagrams/                   ← ERD, use case, sequence diagram
│
├── osrm-data/                      ← Data peta OSRM (setelah setup_osrm.ps1)
└── scripts/
    └── setup_osrm.ps1              ← Download & proses peta East Java
```

---

## Lapisan kecerdasan AI

| Layer | Model | Endpoint | Fungsi |
|-------|-------|----------|--------|
| **Vision** | Llama 3.2 Vision (90B) | `POST /vision/analyze/` | Ekstraksi bahan dari foto nota pasar |
| **Decision** | Nemotron 70B | `POST /decision/suggest-menu` | Rekomendasi menu dari stok bahan |
| **Epsilon** | Nemotron 70B | `POST /decision/calculate-epsilon` | Skor urgensi pembusukan (0.2–0.8) |
| **Routing** | A2C Heuristic | `POST /routing/optimize` | Prioritas rute berdasarkan urgensi kesegaran |
| **Menu (web)** | Gemini 2.0 Flash | `POST /api/menu/recommend` | Rekomendasi menu via Gemini (web only) |

**Alur data utama:**

```
Foto nota → Llama Vision → bahan terdeteksi
                              ↓
                         simpan ke MySQL (/api/ingredients/)
                              ↓
                         Nemotron → saran menu + epsilon score
                              ↓
                         A2C routing → urutan pengiriman optimal
                              ↓
                         Kurir → GPS batch upload → WebSocket → dashboard guru
```

---

## Hasil benchmark (contoh)

Chart ada di `documentation/benchmark_results/`:

| File | Deskripsi |
|------|-----------|
| `api_stability_bench.png` | Stabilitas API Go di bawah beban 10/50/100 user |
| `ai_pipeline_bench.png` | Latensi 4 tahap pipeline AI (Vision→DB→Nemotron→Routing) |
| `routing_consistency_bench.png` | Konsistensi Greedy vs A2C, 50 sekolah, 10 trial |
| `ieee_ors_benchmark.png` | Greedy vs A2C dengan data ORS eksternal |
| `vision_empiric_test.png` | Akurasi ekstraksi field nota vs ground truth |

---

*© 2026 MBG Smart Logistics — Academic & professional excellence.*
