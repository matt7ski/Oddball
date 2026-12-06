import argparse
import logging
from pathlib import Path
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

TABLES = {
    "interactions": "interaction_id",
    "agents": "agent_id",
    "contact_centers": "contact_center_id",
    "service_categories": "category_id",
}

TIMESTAMP_COLS = [
    "timestamp",
    "interaction_start",
    "agent_resolution_timestamp",
    "interaction_end",
]


def load_initial_table(initial_dir: Path, table_name: str, pk: str) -> pd.DataFrame:
    file_path = initial_dir / f"{table_name}.csv"
    df = pd.read_csv(file_path, dtype={pk: str})
    df[pk] = df[pk].str.strip()
    return df.drop_duplicates(subset=[pk], keep="last")


def apply_delta(df: pd.DataFrame, delta_path: Path, pk: str) -> pd.DataFrame:
    if not delta_path.exists():
        logging.info(f"No delta file found at {delta_path}, skipping.")
        return df

    logging.info(f"Applying delta: {delta_path.name}")
    delta_df = pd.read_csv(delta_path, dtype={pk: str})
    if delta_df.empty:
        return df

    delta_df[pk] = delta_df[pk].str.strip()
    delta_df["action"] = delta_df["action"].str.strip().str.lower()

    df_indexed = df.set_index(pk)

    for _, row in delta_df.iterrows():
        record_id = row[pk]
        action = row["action"]
        record_data = row.drop(labels=["action"])

        if action in ("add", "update"):
            df_indexed.loc[record_id] = record_data
        elif action == "delete":
            if record_id in df_indexed.index:
                df_indexed = df_indexed.drop(index=record_id)
        else:
            logging.warning(f"Unknown action '{action}' for {pk}={record_id}")

    return df_indexed.reset_index()


def clean_interactions(interactions: pd.DataFrame) -> pd.DataFrame:
    for col in TIMESTAMP_COLS:
        if col in interactions.columns:
            dt_utc = pd.to_datetime(interactions[col], utc=True, errors="coerce")
            interactions[col] = dt_utc.dt.tz_convert("America/New_York")

    for col in ["channel", "category_id", "agent_id", "contact_center_id"]:
        if col in interactions.columns:
            interactions[col] = interactions[col].astype(str).str.strip()

    interactions["call_duration_minutes"] = pd.to_numeric(
        interactions["call_duration_minutes"], errors="coerce"
    ).fillna(0.0)

    return interactions


def export_df(df: pd.DataFrame, output_path: Path, fmt: str):
    if fmt == "csv":
        df.to_csv(output_path.with_suffix(".csv"), index=False)
    elif fmt == "json":
        df.to_json(output_path.with_suffix(".json"), orient="records", indent=2, date_format="iso")
    elif fmt == "parquet":
        df.to_parquet(output_path.with_suffix(".parquet"), index=False)


def main():
    parser = argparse.ArgumentParser(description="Step 1: Sync initial and delta files to state.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Root data directory")
    parser.add_argument("--output-dir", type=Path, default=Path("output"), help="Root output directory")
    parser.add_argument(
        "--months",
        type=str,
        default="202502,202503",
        help="Comma-separated YYYYMM delta months to process chronologically",
    )
    parser.add_argument(
        "--format",
        choices=["csv", "json", "parquet"],
        default="csv",
        help="Output file format",
    )
    args = parser.parse_args()

    initial_dir = args.data_dir / "initial"
    delta_dir = args.data_dir / "delta"
    state_dir = args.output_dir / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    months = sorted([m.strip() for m in args.months.split(",") if m.strip()])

    for table_name, pk in TABLES.items():
        logging.info(f"Syncing table: {table_name}")
        df = load_initial_table(initial_dir, table_name, pk)

        for month in months:
            delta_file = delta_dir / f"{table_name}_delta_{month}.csv"
            df = apply_delta(df, delta_file, pk)

        if table_name == "interactions":
            df = clean_interactions(df)

        export_df(df, state_dir / table_name, args.format)
        logging.info(f"Saved {table_name} ({len(df)} rows) to {state_dir}")


if __name__ == "__main__":
    main()
