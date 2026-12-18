# Smart Personal Finance Management System — System Architecture

The **Smart Personal Finance Management System** is an enterprise-grade platform designed to parse, validate, categorize, and forecast personal financial transactions from bank and UPI statements (Google Pay, PhonePe, CSV spreadsheets, and manual entries).

```mermaid
flowchart TD
    subgraph Client["Presentation Layer (Streamlit)"]
        UI["Streamlit Dashboard (:8501)"]
        CSS["Custom Financial Theme (main.css)"]
        ClientAPI["Frontend API Client (api_client.py)"]
    end

    subgraph Backend["Application Layer (Flask REST API :5000)"]
        App["Flask App Factory (app.py)"]
        AuthBP["Auth Blueprint (/api/auth)"]
        TxnBP["Transactions Blueprint (/api/transactions)"]
        PredBP["Predict Blueprint (/api/predict)"]
    end

    subgraph Ingestion["Ingestion & Document Pipeline"]
        PDFExtract["PyMuPDF Direct Text Extractor"]
        OCRFallback["Tesseract OCR Fallback (ocr_service.py)"]
        CSVParser["CSV Normalizer (csv_parser.py)"]
        Providers["Provider Detectors (Google Pay / PhonePe)"]
    end

    subgraph CoreServices["Business Logic & ML Engines"]
        TxnService["Transaction Service (dedup, persistence)"]
        Classifier["Categorization Engine (Heuristics + ML Classifier)"]
        Analytics["Finance Analytics (budget tracker, MoM, coverage)"]
        Forecaster["ML Expense Forecaster (RandomForestRegressor)"]
    end

    subgraph Storage["Persistence Layer (SQLite)"]
        DB[("finance.db (SQLite)")]
        Tables["users | sessions | transactions | user_budgets | category_corrections | import_history"]
    end

    UI --> ClientAPI
    ClientAPI --> Backend
    TxnBP --> Ingestion
    Ingestion --> TxnService
    TxnService --> Classifier
    TxnService --> DB
    PredBP --> Forecaster
    TxnBP --> Analytics
    Analytics --> DB
    Forecaster --> DB
```

---

## 2. Ingestion & Document Processing Pipeline

The document pipeline processes PDF statements and CSV files through a unified, multi-stage architecture:

```mermaid
flowchart LR
    A["Uploaded Statement (PDF / CSV)"] --> B{"File Type?"}
    B -- "PDF" --> C["PyMuPDF Page Analysis"]
    C --> D{"Meaningful Text?"}
    D -- "Yes" --> E["Direct Text Extraction"]
    D -- "No (Scanned)" --> F["Tesseract OCR Fallback (200 DPI)"]
    F --> G["OCR Text Stream"]
    E --> H["Provider Detection (GPay / PhonePe)"]
    G --> H
    B -- "CSV" --> I["Column Normalization & Aliasing"]
    I --> J["Row-level Validation & Parsing"]
    H --> K["Transaction Parser & Normalizer"]
    K --> L["Duplicate Detection (UPI Ref / SHA256 Fingerprint)"]
    J --> L
    L --> M["Category Resolution Hierarchy"]
    M --> N["SQLite Atomic Persistence"]
```

---

## 3. Categorization Hierarchy

Every transaction passes through a 7-tier deterministic-first categorization hierarchy:

1. **User Corrections**: Saved in `category_corrections` table; overrides all heuristics for matching merchants.
2. **Own-Account Transfers**: Detected using user account name matching and keywords (e.g., self-transfers).
3. **Refunds & Reversals**: Merchant cashbacks and reversal credits (e.g., Meesho refunds, cashback credits).
4. **Configurable Keyword Rules**: High-confidence merchant mappings (Swiggy, Zomato, Uber, Apollo, Netflix, etc.).
5. **Personal Transfers (P2P)**: Peer-to-peer transfers identified via recipient name heuristics.
6. **Machine Learning Classifier**: Scikit-learn TF-IDF + Logistic Regression / Naive Bayes fallback (`classifier_model.pkl`).
7. **Uncategorized Fallback**: Default category for unclassified entries when confidence < threshold.

---

## 4. Machine Learning Expense Forecaster

- **Model**: `RandomForestRegressor` (`models/expense_model_v2.pkl`).
- **Target Variable**: Next-month total consumption debits (excluding transfers and refunds).
- **History Requirement**: Minimum 2 distinct calendar months of transactions.
- **Features**: Lagged consumption debits, rolling multi-month averages, category expense breakdowns, income and budget inputs.
- **Safety**: Chronological time-series ordering strictly enforced; no synthetic or future data leakage.

---

## 5. Budget Tracking & Actionable Guidance

- **1-to-1 Month Isolation**: Budget targets are strictly compared against a single calendar month's actual consumption. Multi-month selections isolate the latest active month to avoid multi-month skew.
- **Status Thresholds**:
  - `< 80.0%`: Within Budget (`success`)
  - `80.0% - 99.9%`: Approaching Limit (`warning`)
  - `≥ 100.0%`: Budget Exceeded (`error`)
- **Actionable Guidance**: Partitions categories into Discretionary vs. Essential, calculates MoM shifts, and computes realistic 10%–20% trim targets while preserving essential expenses.
