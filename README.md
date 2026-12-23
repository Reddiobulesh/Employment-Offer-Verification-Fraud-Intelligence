# VeritasOffer — Real-Time Fake Offer Letter Detection & Verification System

**VeritasOffer** is a full-stack **Cybersecurity, Document Forensics, and OSINT Verification** platform that analyzes employment and internship offer letters in real time to detect phishing, impersonation, and advance-fee recruitment scams.

---

## 1. Cybersecurity Scope

Employment offer scams are a form of **social-engineering and advance-fee phishing** where attackers forge corporate offer letters, impersonate HR teams, embed malicious/shortened URLs or QR codes, or request registration fees, UPI transfers, or OTPs. VeritasOffer defends candidates through four security layers:

1. **Social-Engineering & Fraud Intelligence** (`server/app/verification/fraud_intelligence.py`)
   - Rule-based NLP + `scikit-learn` TF-IDF Logistic Regression classifier detecting advance-fee/security-deposit demands, personal UPI/bank transfers, OTP/credential harvesting, high-pressure urgency coercion, and no-interview scams.
2. **Digital Document & OCR Forensics** (`server/app/extraction/`, `server/app/verification/document_forensics.py`)
   - Extracts text, embedded links, fonts, and metadata from **PDF** (`PyMuPDF`, `pdfplumber`), **DOCX** (`python-docx`), and **Images** (`Tesseract OCR` + Windows built-in `Windows.Media.Ocr` fallback).
   - Inspects PDF metadata for consumer editing/tampering tools (`Canva`, `Photoshop`, `GIMP`, `CamScanner`, `Picsart`, `Adobe Express`) and excessive font-family tampering.
   - Decodes embedded **QR codes** via `OpenCV` (`cv2.QRCodeDetector`) and validates target URLs.
   - Classifies non-offer documents (e.g., Resumes/CVs, invoices, academic records) via `classify_offer_letter_document` and assigns **`0.0%` (`Not an Offer Letter`)**.
3. **Real-Time OSINT, Website, Domain & Registry Checks** (`server/app/verification/`)
   - Automatically discovers and verifies the company's official website and identity across **GLEIF**, **Wikidata**, **Wikipedia**, **Public Company Directory**, **RDAP/WHOIS**, **DNS** (`dnspython`), live **HTTP/TLS**, and **URLScan.io** (plus optional Google Safe Browsing, VirusTotal, MCA, GST, and Adzuna API keys).
   - Checks `CIN` structural format and `GSTIN` Mod-36 checksums, and flags URL shorteners, raw IP links, high-abuse TLDs, and QR-to-domain mismatches.
4. **Defensive Application Security (AppSec) & Privacy** (`server/app/utils/security.py`, `server/app/utils/validators.py`, `server/app/main.py`)
   - **SSRF Protection**: `is_safe_public_url` blocks `localhost`, private, loopback, link-local, and reserved IPs before outbound requests.
   - **Upload Hardening**: Enforces extension allowlists (`.pdf`, `.docx`, `.jpg`, `.jpeg`, `.png`), 10 MB size cap, MIME checks, magic-byte header validation (`%PDF-`, PNG, JPEG, DOCX ZIP structure), filename sanitization, and path traversal guards.
   - **API Hardening & Privacy**: `slowapi` rate limiting (`30/minute` default), security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`), and automatic deletion of uploaded files once verification completes.

---

## 2. Verification & Scoring Model

- **17-Step Real-Time Pipeline** (`server/app/services/verification_engine.py`): Streams live progress over **WebSockets** (`/ws/scan/{scan_id}`) with HTTP polling fallback.
- **Offer Letter Classification**: Resumes/CVs and non-offer files immediately return **`0.0%`** and **`This Is Not an Offer Letter`**.
- **Verdict Threshold (`55%`)**:
  - **Overall Score `> 55%`** → **`Genuine Offer Letter`**
  - **Overall Score `<= 55%`** → **`Fake Offer Letter`**
- **Dashboard Breakdown** (`client/src/pages/Results.jsx`):
  - Single responsive speedometer card showing **Fake / Genuine** verdict and overall percentage on the left and the gauge on the right.
  - **Verified Points** (`+X.X%`) and **Suspicious Points** (`-Y.Y%`) combine to **100%**, with downloadable **PDF forensic reports** (`ReportLab`).

---

## 3. Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, Vite, Tailwind CSS, React Router, Axios, Framer Motion, Lucide Icons, Vitest, Testing Library |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, asyncio, WebSockets, SlowAPI |
| **Forensics & ML** | PyMuPDF (`fitz`), pdfplumber, pypdf, python-docx, OpenCV, Pillow, pytesseract, Tesseract OCR, scikit-learn, XGBoost |
| **OSINT & Reports** | httpx, BeautifulSoup4, dnspython, python-whois, ReportLab |
| **Storage & Queue** | MongoDB (`pymongo`, with automatic in-memory fallback), optional Redis + Celery |

---

## 4. Project Structure

```text
offer-letter-verifier/
├── client/                         # React + Vite frontend (port 5173)
│   ├── src/
│   │   ├── components/
│   │   │   ├── common/             # Header, Footer
│   │   │   ├── gauges/             # SpeedometerGauge
│   │   │   ├── upload/             # DropzoneUpload
│   │   │   └── verification/       # LiveChecklist
│   │   ├── pages/                  # Home, LiveAnalysis, Results
│   │   ├── services/               # Axios API client & WebSocket client
│   │   ├── styles/                 # Tailwind + Inter / Roboto Mono theme
│   │   └── __tests__/              # Vitest + RTL unit tests
│   ├── vite.config.js              # Dev server + /api and /ws proxy
│   └── package.json
├── server/                         # FastAPI backend (port 8000)
│   ├── app/
│   │   ├── extraction/             # PDF, DOCX, OCR, and structured detail extractors
│   │   ├── models/                 # Pydantic schemas
│   │   ├── routes/                 # upload, verification, extraction, reports
│   │   ├── scoring/                # authenticity_score, fraud_risk_score, evidence_coverage
│   │   ├── services/               # verification_engine, report_service, websocket_manager, celery_worker
│   │   ├── utils/                  # security (upload/magic bytes), validators (SSRF/CIN/GSTIN/URL)
│   │   ├── verification/           # company, website, domain, job, salary, recruiter, forensics, fraud, cross-check
│   │   ├── config.py
│   │   ├── database.py
│   │   └── main.py
│   ├── tests/                      # Pytest unit & integration tests
│   ├── Dockerfile
│   └── requirements.txt
├── render.yaml                     # Render deployment config
└── README.md
```

---

## 5. Setup & Environment Configuration

### Prerequisites
- **Python 3.12+**
- **Node.js 18+** and **npm**
- **Tesseract OCR** (optional on Windows—auto-detected from `TESSERACT_CMD`, `PATH`, `%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe`, or `C:\Program Files\Tesseract-OCR\tesseract.exe`, with Windows built-in OCR fallback)

### Environment Files
- **Backend (`server/.env`)** — copy from `server/.env.example`:
  - `MONGODB_URI` (optional; falls back to in-memory store if offline)
  - `TESSERACT_CMD` (path to `tesseract.exe` on Windows or `/usr/bin/tesseract` on Linux/Docker)
  - Optional API keys: `VIRUSTOTAL_API_KEY`, `GOOGLE_SAFE_BROWSING_API_KEY`, `MCA_API_KEY` / `MCA_API_URL`, `GST_API_KEY` / `GST_API_URL`, `ADZUNA_APP_ID` / `ADZUNA_APP_KEY`
- **Frontend (`client/.env`)** — copy from `client/.env.example`:
  - `VITE_API_BASE_URL=http://localhost:8000`
  - `VITE_WS_BASE_URL=ws://localhost:8000`

---

## 6. Commands to Run the Project

Run the backend and frontend in **two separate terminals** from the repository root (`offer-letter-verifier`).

### Terminal 1 — Start Backend (`server/`, Port `8000`)

> Always pass `--reload-dir app` when using `--reload` so WatchFiles ignores `venv/`, `uploads/`, and `reports/`.

**Windows PowerShell:**
```powershell
cd server
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --reload-dir app --host 0.0.0.0 --port 8000
```

*(First-time setup if `server/venv` does not exist yet:)*
```powershell
cd server
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

- Health check: `http://localhost:8000/health`
- Interactive API docs: `http://localhost:8000/docs`

### Terminal 2 — Start Frontend (`client/`, Port `5173`)

```powershell
cd client
npm run dev
```

*(First-time setup if `client/node_modules` does not exist yet:)*
```powershell
cd client
npm install
```

- Web App URL: `http://localhost:5173` (proxies `/api` and `/ws` to `http://localhost:8000` via `vite.config.js`).

---

## 7. Testing, Production Build & Docker

### Run Tests
```powershell
# Backend tests (from server/)
.\venv\Scripts\python.exe -m pytest -q

# Frontend tests (from client/)
npm test
```

### Frontend Production Build
```powershell
cd client
npm run build
npm run preview
```

### Docker (Backend)
```powershell
cd server
docker build -t veritas-offer-api .
docker run -p 8000:8000 --env-file .env veritas-offer-api
```

---

## 8. API Endpoints

| Method & Path | Purpose |
| --- | --- |
| `GET /health` | Service and database health check |
| `POST /api/upload` | Validate & upload offer letter (`PDF`, `DOCX`, `JPG`, `PNG`) |
| `POST /api/analyze/{scan_id}` | Start the 17-step verification pipeline |
| `GET /api/scan/{scan_id}` | Poll scan status and live step progress |
| `WS /ws/scan/{scan_id}` | Real-time WebSocket progress stream |
| `GET /api/scan/{scan_id}/results` | Full summary, findings, extracted details, and steps |
| `GET /api/scan/{scan_id}/extracted` | Extracted offer-letter fields |
| `GET /api/scan/{scan_id}/findings` | Trusted, suspicious, and unverified findings |
| `GET /api/scan/{scan_id}/report` | Download generated forensic PDF report |
| `DELETE /api/scan/{scan_id}` | Delete scan records and uploaded artifact |
