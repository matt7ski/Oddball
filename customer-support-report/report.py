import argparse
import logging
from pathlib import Path
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


def read_df(path: Path, fmt: str) -> pd.DataFrame:
    full_path = path.with_suffix(f".{fmt}")
    if fmt == "csv":
        return pd.read_csv(full_path)
    elif fmt == "json":
        return pd.read_json(full_path)
    elif fmt == "parquet":
        return pd.read_parquet(full_path)
    raise ValueError(f"Unsupported format: {fmt}")


def export_df(df: pd.DataFrame, output_path: Path, fmt: str):
    if fmt == "csv":
        df.to_csv(output_path.with_suffix(".csv"), index=False)
    elif fmt == "json":
        df.to_json(output_path.with_suffix(".json"), orient="records", indent=2, date_format="iso")
    elif fmt == "parquet":
        df.to_parquet(output_path.with_suffix(".parquet"), index=False)


def build_support_report(
    interactions: pd.DataFrame,
    contact_centers: pd.DataFrame,
    service_categories: pd.DataFrame,
) -> pd.DataFrame:
    df = interactions.copy()

    # Parse EST timestamps and extract YYYY-MM
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert("America/New_York")
    df["month"] = df["timestamp"].dt.strftime("%Y-%m")

    # Join dimensions and replace missing/deleted dimension references with 'Unknown'
    df = df.merge(
        contact_centers[["contact_center_id", "contact_center_name"]],
        on="contact_center_id",
        how="left",
    )
    df = df.merge(
        service_categories[["category_id", "department"]],
        on="category_id",
        how="left",
    )

    df["contact_center_name"] = df["contact_center_name"].fillna("Unknown")
    df["department"] = df["department"].fillna("Unknown")

    # Identify phone calls and isolate phone call duration
    df["is_phone_call"] = (df["channel"].str.strip().str.lower() == "phone").astype(int)
    df["phone_call_duration"] = df["call_duration_minutes"].where(
        df["is_phone_call"] == 1, 0.0
    )

    report = (
        df.groupby(["month", "contact_center_name", "department"], as_index=False)
        .agg(
            total_interactions=("interaction_id", "count"),
            total_calls=("is_phone_call", "sum"),
            total_call_duration=("phone_call_duration", "sum"),
        )
        .sort_values(["month", "contact_center_name", "department"])
    )

    report["total_call_duration"] = report["total_call_duration"].round(2)
    return report


def main():
    parser = argparse.ArgumentParser(description="Step 2: Generate support_report from synced state.")
    parser.add_argument("--output-dir", type=Path, default=Path("output"), help="Root output directory")
    parser.add_argument(
        "--format",
        choices=["csv", "json", "parquet"],
        default="csv",
        help="Input/output file format",
    )
    args = parser.parse_args()

    state_dir = args.output_dir / "state"
    reports_dir = args.output_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    logging.info(f"Reading synced tables from {state_dir}")
    interactions = read_df(state_dir / "interactions", args.format)
    contact_centers = read_df(state_dir / "contact_centers", args.format)
    service_categories = read_df(state_dir / "service_categories", args.format)

    report = build_support_report(interactions, contact_centers, service_categories)

    report_path = reports_dir / "support_report"
    export_df(report, report_path, args.format)
    logging.info(f"Saved support_report ({len(report)} rows) to {reports_dir}")


if __name__ == "__main__":
    main()
