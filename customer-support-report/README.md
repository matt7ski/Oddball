# Customer Support Interaction Data Pipeline

A Python ETL pipeline that sequentially synchronizes monthly contact center interaction and dimension delta files, handles deleted dimension records, and generates aggregated monthly support reports (where UTC timestamps are converted to Eastern Time (`America/New_York`)).

---

## Project Structure

```text
├── data/
│   ├── initial/                 # Baseline extracts (end of January 2025)
│   │   ├── agents.csv
│   │   ├── contact_centers.csv
│   │   ├── interactions.csv
│   │   └── service_categories.csv
│   └── delta/                   # Monthly change files (<table_name>_delta_<YYYYMM>.csv)
│       ├── agents_delta_202502.csv
│       ├── ...
├── output/
│   ├── state/                   # Step 1 output: Current-state fact and dimension tables
│   └── reports/                 # Step 2 output: Aggregated support_report
├── requirements.txt             # Python package dependencies
├── sync.py                      # Step 1: Chronological delta sync & data cleaning
└── report.py                    # Step 2: Report aggregation & dimension enrichment
```

---

## Prerequisites & Setup

### 1. Requirements
* **Python 3.9+**
* Dependencies listed in `requirements.txt`:
  * `pandas>=2.0.0`
  * `pyarrow>=14.0.0` (required for Parquet export/import support)

### 2. Installation
Create a virtual environment and install the required packages:

```bash
python -m venv venv
source venv/bin/activate        # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

---

## Usage & CLI Arguments

Run the pipeline sequentially: first synchronize the raw data with `sync.py`, then generate the aggregated report with `report.py`.

### Step 1: Sync Initial & Delta Files (`sync.py`)
Loads the baseline files from `data/initial/`, applies `add`, `update`, and `delete` actions from `data/delta/` in chronological order, and writes the final tables to `output/state/`.

**CLI Arguments:**

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--data-dir` | `data` | Path to the root directory containing `initial/` and `delta/` folders. |
| `--output-dir` | `output` | Path to the root output directory (creates `output/state/`). |
| `--months` | `202502,202503` | Comma-separated `YYYYMM` delta months to apply chronologically. |
| `--format` | `csv` | Output file format (`csv`, `json`, or `parquet`). |

**Example Commands:**
```bash
# Run with default settings (processes 202502 & 202503, exports CSV)
python sync.py

# Process specific months and export to Parquet
python sync.py --months 202502,202503 --format parquet

# Use custom input and output directories
python sync.py --data-dir ./raw_data --output-dir ./build --format json
```

---

### Step 2: Generate Support Report (`report.py`)
Reads the synchronized state tables from `output/state/`, joins `interactions` with `contact_centers` and `service_categories`, converts UTC timestamps to `America/New_York`, replaces missing/deleted dimension lookups with `Unknown`, and saves `support_report` to `output/reports/`.

**CLI Arguments:**

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--output-dir` | `output` | Path to the root output directory containing `state/` (creates `output/reports/`). |
| `--format` | `csv` | File format to read from `state/` and write to `reports/` (`csv`, `json`, or `parquet`). |

**Example Commands:**
```bash
# Generate support_report.csv from output/state/
python report.py

# Generate support_report.parquet (must match the format used in sync.py)
python report.py --format parquet
```

---

## Output Schema (`support_report`)

The generated report in `output/reports/support_report.<ext>` aggregates metrics by month, contact center, and department:

| Column | Type | Description |
| :--- | :--- | :--- |
| `month` | String | Interaction month (`YYYY-MM`) in Eastern Time (`America/New_York`). |
| `contact_center_name` | String | Name of the contact center (`Unknown` if deleted/missing). |
| `department` | String | Department mapped from `service_categories` (`Unknown` if deleted/missing). |
| `total_interactions` | Integer | Total count of interactions across all channels. |
| `total_calls` | Integer | Total count of interactions where `channel == "phone"`. |
| `total_call_duration` | Float | Sum of `call_duration_minutes` for phone calls, rounded to 2 decimal places. |

---

## Key Processing Rules & Assumptions
* **Chronological Delta Processing:** Delta months passed via `--months` are sorted automatically (`YYYYMM`) so updates and deletions are applied in strict chronological order.
* **Timezone Standardization:** All raw UTC timestamps (`timestamp`, `interaction_start`, `agent_resolution_timestamp`, `interaction_end`) are converted to `America/New_York` before deriving the reporting `month`.
* **Deleted Dimensions:** Left joins are used when enriching interactions. Any `contact_center_id` or `category_id` removed via a `delete` action in a delta file resolves to `"Unknown"` rather than dropping the interaction record.
* **Call Duration Isolation:** Non-phone channels contribute `0.0` to `total_call_duration` and `0` to `total_calls`, while still counting toward `total_interactions`.
