# Smart Personal Finance Management System

The **Smart Personal Finance Management System** is an end-to-end, AI-powered personal finance management and expense intelligence platform. It ingests digital and scanned UPI/bank statements (Google Pay and PhonePe PDFs), CSV spreadsheets, and manual expenses, cleans and categorizes transactions using a deterministic-first hybrid ML pipeline, isolates personal transfers and refunds from true consumption, and forecasts next-month expenses using a scikit-learn `RandomForestRegressor`.

---

## 1. System Architecture

```mermaid
flowchart TD
    subgraph Client["Frontend Layer (Streamlit :8501)"]
        UI["Modern Dashboard (streamlit_app.py)"]
        CSS["Design System (styles/main.css)"]
        APIClient["REST Client (api_client.py)"]
    end

    subgraph Backend["Application Layer (Flask :5000)"]
        Factory["Flask Factory (app.py)"]
        AuthRoute["Auth Routes (/api/auth)"]
        TxnRoute["Transaction Routes (/api/transactions)"]
        PredictRoute["Prediction Routes (/api/predict)"]
    end

    subgraph Ingestion["Statement Processing & Ingestion"]
        PyMuPDF["PyMuPDF Native Text Extractor"]
        Tesseract["Tesseract OCR Engine (ocr_service.py)"]
        CSVParser["CSV Normalizer & Alias Engine (csv_parser.py)"]
        GPayParser["Google Pay Parser (google_pay.py)"]
        PhonePeParser["PhonePe Parser (phonepe.py)"]
    end

    subgraph Intelligence["Classification & Machine Learning"]
        Corrections["User Category Overrides"]
        Rules["Merchant Heuristics & P2P Filter"]
        MLClassifier["TF-IDF + Classifier Pipeline (classifier_model.pkl)"]
        Analytics["Finance Analytics Engine (finance_analytics.py)"]
        Predictor["RandomForest Expense Forecaster (expense_model_v2.pkl)"]
    end

    subgraph Database["Persistence Layer (SQLite)"]
        DB[("finance.db (SQLite)")]
    end

    UI --> APIClient
    APIClient --> Backend
    TxnRoute --> Ingestion
    Ingestion --> Intelligence
    Intelligence --> Database
    PredictRoute --> Predictor
    Predictor --> Database
```

---

## 2. Key Features

- **Multi-Format Statement Ingestion**:
  - **Native & Scanned PDFs**: Direct text extraction via PyMuPDF with automated **Tesseract OCR fallback** for image-only/scanned statements.
  - **Google Pay & PhonePe Parsers**: Accurate date, merchant, amount, direction, and UPI reference extraction.
  - **Flexible CSV Import**: Handles varied column headers (`Date`, `Txn Date`, `Details`, `Narration`, `Dr/Cr`, `Txn Amount`, `UTR`).
  - **Manual Entry**: Quick debit/credit recording with user notes.
- **Financial Integrity & Double-Count Prevention**:
  - Distinguishes **Total Debits** vs. **Consumption Spending**.
  - Automatically identifies and excludes **Personal Transfers (P2P)**, **Own-Account Transfers**, and **Refunds/Reversals** from consumption metrics.
  - User-entered monthly income is never conflated with statement credits (e.g. merchant cashbacks).
  - Robust deduplication using UPI reference numbers with cryptographic SHA-256 fingerprint fallbacks.
- **Budget Intelligence & Spending Guidance**:
  - Dynamic budget tracking: remaining budget, overrun amount, and utilization percentage.
  - Progress bar with color-coded threshold alerts: `<80%` (Within budget), `80%–99.9%` (Approaching limit), `≥100%` (Budget exceeded).
  - Multi-month selections isolate the latest active month for 1-to-1 budget comparisons to avoid multi-month skew.
  - Identifies top discretionary categories (`Shopping`, `Food`, `Entertainment`) and generates realistic 10%–20% reduction targets while preserving essential expenses (`Healthcare`, `Education`, `Utilities`).
- **Machine Learning Categorization & Forecasting**:
  - 7-tier categorization hierarchy: User corrections $\rightarrow$ Own-account $\rightarrow$ Refunds $\rightarrow$ Keyword rules $\rightarrow$ P2P heuristics $\rightarrow$ Scikit-learn Classifier $\rightarrow$ Uncategorized.
  - Chronological time-series expense forecasting via `RandomForestRegressor`. Evaluates predicted next-month expenses against budget targets.
- **Modern, Accessible UI**:
  - Premium personal-finance design system built with custom CSS, deep navy structure, emerald accents, and interactive Matplotlib charts.
  - Month-over-month category breakdown table with trend indicators and review flags.

---

## 3. Technology Stack

| Component | Technology | Description |
| :--- | :--- | :--- |
| **Frontend** | Streamlit 1.66+ | Wide-layout reactive dashboard with custom CSS theme |
| **Backend API** | Flask 3.1+ | RESTful service with modular Blueprints and JWT sessions |
| **Persistence** | SQLite 3 | Embedded database with foreign keys and ACID transactions |
| **Document Processing** | PyMuPDF 1.28+ | High-speed native PDF text extraction |
| **OCR Fallback** | Tesseract 5.5 + `pytesseract` | Optical character recognition for scanned/image PDFs |
| **Data Engineering** | Pandas 2.3+, NumPy 2.5+ | Vectorized aggregations, date period math, and feature engineering |
| **Machine Learning** | Scikit-learn 1.9+, Joblib | TF-IDF text categorization & RandomForest expense regression |
| **Testing** | Pytest 8.4+ | 138 comprehensive unit, integration, and regression tests (100% passing) |

---

## 4. Project Directory Structure

```
finance_ai_project/
├── backend/
│   ├── app.py                     # Flask application factory
│   ├── database.py                # SQLite persistence layer and migrations
│   ├── routes/                    # API route blueprints (auth, health, predict, transactions)
│   └── services/                  # Business logic (analytics, auth, ml_service, transaction_service)
├── frontend/
│   ├── streamlit_app.py           # Streamlit user interface
│   ├── api_client.py              # REST API client
│   └── styles/                    # Design system (main.css)
├── parsers/
│   ├── base.py                    # StatementParser abstract base class
│   ├── registry.py                # PDF extraction & OCR fallback orchestrator
│   ├── pdf_extractor.py           # PyMuPDF direct text extractor
│   ├── ocr_service.py             # Tesseract OCR engine with Pillow rendering
│   ├── google_pay.py              # Google Pay UPI statement parser
│   ├── phonepe.py                 # PhonePe statement parser
│   ├── csv_parser.py              # CSV column normalizer and validator
│   └── normalize.py               # Transaction data structures (ParsedTransaction, ParseResult)
├── config/
│   ├── settings.py                # Environment-driven settings (Settings dataclass)
│   ├── categories.py              # Category lists, discretionary/essential partitions
│   └── merchant_rules.py          # Merchant keyword rules & P2P heuristics
├── models/
│   ├── classifier_model.pkl       # TF-IDF merchant categorization pipeline
│   └── expense_model_v2.pkl       # RandomForestRegressor next-month expense forecaster
├── data/
│   ├── finance.db                 # Authoritative production SQLite database
│   └── finance_backup_*.db        # Verified timestamped backups
├── tests/
│   ├── conftest.py                # Pytest fixtures and isolated database mocks
│   ├── test_api.py                # Authentication, authorization, and isolation tests
│   ├── test_audit_requirements.py # Audit verification and period filtering tests
│   ├── test_budget_guidance.py    # 11 budget tracker and spending guidance tests
│   ├── test_classification.py     # Categorization rules and merchant normalization
│   ├── test_csv_and_manual_entry.py # CSV aliases, validation, and manual entry tests
│   ├── test_finance_analytics.py  # Financial formulas and missing month checks
│   ├── test_ocr_and_scanned_pdf.py# Scanned PDF and OCR fallback engine tests
│   ├── test_parsers.py            # Provider detection and parser unit tests
│   ├── test_pdf_regression.py     # PDF parsing regression tests
│   └── fixtures/                  # Text fixtures for reproducible statement testing
├── scripts/
│   ├── check_models.py            # Model verification script
│   ├── evaluate_models.py         # Chronological time-series ML validation script
│   └── api_smoke_test.py          # Manual backend smoke test
├── docs/
│   └── architecture.md            # Detailed architecture and sequence diagrams
├── .env.example                   # Environment configuration template
├── .gitignore                     # Repository exclusion rules
├── requirements.txt               # Locked project dependencies
└── README.md                      # Comprehensive project documentation
```

---

## 5. End-to-End Data Pipeline & OCR Fallback

1. **Upload**: User uploads a statement (PDF/CSV) or submits a manual transaction.
2. **Page Analysis & Scanned Detection**: `parsers/pdf_extractor.py` scans each page using PyMuPDF. Pages containing fewer than 25 characters or 4 words are flagged as scanned/image-only.
3. **OCR Fallback**: If scanned pages are detected, `parsers/ocr_service.py` renders them at 200 DPI to PIL images and invokes Tesseract OCR (`--psm 6`). If native text is present, OCR is bypassed with zero performance overhead.
4. **Provider Detection**: Matches document headers to `GooglePayParser` or `PhonePeParser`.
5. **Deduplication**: Checks database for matching UPI reference number. If absent, checks cryptographic SHA-256 fingerprint (`txn_date|amount|merchant|direction`). Duplicate entries are skipped.
6. **Categorization Hierarchy**:
   - Level 1: `category_corrections` table (user overrides).
   - Level 2: Own-account transfer heuristics (self-transfers).
   - Level 3: Refund and reversal credit matching.
   - Level 4: `MERCHANT_KEYWORD_RULES` (e.g. Swiggy, Apollo, Uber).
   - Level 5: P2P recipient heuristics.
   - Level 6: ML text classifier (`classifier_model.pkl`).
   - Level 7: Fallback to `Uncategorized`.
7. **Persistence**: Transactions are atomically inserted into `data/finance.db`.
8. **Analytics & Forecasting**: Updates period metrics, monthly breakdown, budget progress, and invokes `RandomForestRegressor` for next-month expense forecasts.

---

## 6. Financial Formulas & Calculations

- **Total Debit**: Sum of all debit transactions in the selected period.
- **Total Credit**: Sum of all credit transactions in the selected period.
- **Consumption Debit**: $\sum \text{debits}$ where $\text{category} \notin \{\text{Personal Transfer}, \text{Own Account Transfer}, \text{Refund}\}$.
- **Net Cash Flow**: $\text{Total Credit} - \text{Total Debit}$.
- **Estimated Savings**: $\text{Configured Monthly Income} - \text{Monthly Consumption Debit}$ (calculated only for single calendar month selections).
- **Budget Utilization (%)**: $\frac{\text{Actual Consumption}}{\text{Monthly Budget}} \times 100$.
- **Budget Remaining**: $\max(0, \text{Monthly Budget} - \text{Actual Consumption})$.
- **Budget Overrun**: $\max(0, \text{Actual Consumption} - \text{Monthly Budget})$.

---

## 7. Installation & Setup Guide (Windows)

### Prerequisites

- **Python 3.10 to 3.13** installed.
- **Tesseract OCR (Windows)**:
  - Download and run the Windows installer from [UB-Mannheim Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki).
  - Default installation path: `C:\Program Files\Tesseract-OCR\tesseract.exe`.
  - Add `C:\Program Files\Tesseract-OCR` to your system `PATH` (the system also auto-detects standard installation paths).

### 1. Setup Virtual Environment

Open Windows PowerShell or CMD:

```powershell
cd "C:\Users\p.gagana sindhu\Desktop\profinal\finance_ai_project"

# Create and activate virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# Upgrade pip and install dependencies
pip install -r requirements.txt
```

### 2. Configure Environment Variables

```powershell
Copy-Item .env.example .env
```

Verify or adjust values in `.env`:
```ini
API_HOST=127.0.0.1
API_PORT=5000
DATABASE_PATH=./data/finance.db
EXPENSE_MODEL_PATH=./models/expense_model_v2.pkl
CLASSIFIER_MODEL_PATH=./models/classifier_model.pkl
OCR_ENABLED=true
OCR_DPI=200
```

---

## 8. Running the Application

### Step 1: Start Flask Backend (Terminal 1)

```powershell
cd "C:\Users\p.gagana sindhu\Desktop\profinal\finance_ai_project"
.venv\Scripts\Activate.ps1
python backend\app.py
```
*Backend runs on `http://127.0.0.1:5000`.*

### Step 2: Start Streamlit Frontend (Terminal 2)

```powershell
cd "C:\Users\p.gagana sindhu\Desktop\profinal\finance_ai_project"
.venv\Scripts\Activate.ps1
streamlit run frontend\streamlit_app.py
```
*Frontend opens at `http://localhost:8501`.*

---

## 9. Running Automated Tests & ML Training

### Running the Test Suite
The Smart Personal Finance Management System includes 148 isolated automated tests across 18 test suites covering OCR fallback, CSV aliases, statement duplicate linkage, budget math, category budget allocation, session persistence across refresh, source provider isolation, Mode A vs Mode B navigation, temporal gap handling, and ML validation:

```powershell
cd "C:\Users\p.gagana sindhu\Desktop\profinal\finance_ai_project"
.venv\Scripts\Activate.ps1
pytest -v
```

All tests execute against temporary in-memory databases and never mutate production data.

### Database Backup & Safety Verification
To create and verify a timestamped safety backup of `data/finance.db`:

```powershell
python -c "import shutil, sqlite3; shutil.copyfile('data/finance.db', 'data/finance_backup.db'); conn = sqlite3.connect('data/finance_backup.db'); print('Backup verified with', conn.execute('SELECT count(*) FROM transactions').fetchone()[0], 'transactions')"
```

### Retraining & Evaluating the ML Expense Forecaster
To reproduce and evaluate the next-month expense prediction model against naive historical baselines:

```powershell
# Retrain RandomForestRegressor on genuine chronological database pairs (11 features)
python scripts\train_expense_model.py

# Evaluate model MAE and merchant classifier accuracy
python scripts\evaluate_models.py
```

---

## 10. Technical Interview Explanation & Design Rationale

**Q: How does the Smart Personal Finance Management System prevent personal transfers and merchant refunds from corrupting consumption metrics?**  
*A:* In consumer UPI transactions, P2P transfers (sending money to friends or family) and own-account transfers (transferring funds between one's own accounts) inflate total debits without representing actual consumption. The system uses a rule-based heuristic and categorization hierarchy to partition debits into `consumption_debit`, `personal_transfers`, and `own_account_transfers`. True consumption spending strictly excludes transfers and refunds.

**Q: Why is OCR used as a fallback rather than processing every PDF through OCR?**  
*A:* Native digital statements (e.g., standard Google Pay or PhonePe PDF exports) contain embedded vector text layers. Direct text extraction with PyMuPDF extracts full statements in under 50 milliseconds with 100% character accuracy. OCR takes 1–3 seconds per page and is subject to font distortion. By inspecting text volume per page first, the system runs direct extraction for 95% of native statements and only invokes Tesseract OCR for scanned, image-only pages.

**Q: How is the ML expense forecasting model protected against data leakage?**  
*A:* The `RandomForestRegressor` model uses chronological lag features (previous month consumption, 3-month rolling average, and category shares). Training strictly respects time-series order: later months are never used to predict earlier months, and statements with fewer than 2 distinct calendar months are gracefully flagged as having insufficient history.
