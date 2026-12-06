import argparse
import logging
from pathlib import Path
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

def clean_boolean(series: pd.Series) -> pd.Series:
    """Standardize true/false type strings into native nullable boolean."""
    true_vals = {"y", "yes", "true", "1", "t", "active"}
    false_vals = {"n", "no", "false", "0", "f", "inactive"}
    normalized = series.astype(str).str.strip().str.lower()
    return normalized.map(
        lambda x: True if x in true_vals else (False if x in false_vals else pd.NA)
    ).astype("boolean")

def clean_currency(series: pd.Series) -> pd.Series:
    """Strip currency symbols/commas and convert to numeric float."""
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = series.astype(str).str.replace(r"[$,\s]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")

def save_dataframe(df: pd.DataFrame, output_path: Path, file_format: str) -> None:
    """Persist DataFrame to CSV, Parquet, or JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    file_format = file_format.lower()

    if file_format == "csv":
        df.to_csv(output_path.with_suffix(".csv"), index=False)
    elif file_format == "parquet":
        df.to_parquet(output_path.with_suffix(".parquet"), index=False)
    elif file_format == "json":
        df.to_json(
            output_path.with_suffix(".json"),
            orient="records",
            indent=2,
            date_format="iso",
        )
    else:
        raise ValueError(f"Unsupported format: {file_format}")

    logger.info(f"Saved: {output_path.with_suffix('.' + file_format)}")

def ingest_and_clean(input_dir: Path, staging_dir: Path) -> dict[str, pd.DataFrame]:
    """Ingest raw CSVs, enforce schema/types, handle nulls, deduplicate, and persist."""
    logger.info("Starting ingestion and cleaning phase...")

    # Customers
    customers = pd.read_csv(input_dir / "customers.csv", dtype=str)
    customers = customers.dropna(subset=["customer_id"]) #Drop record when id is missing
    customers = customers.apply(lambda col: col.str.strip() if col.dtype == "object" else col) #Strip leading and trailing whitespace
    customers = customers.drop_duplicates(subset=["customer_id"], keep="last") #Keep only last duplicate record

    customers["name"] = customers["name"].fillna("Unknown") #Fill missing
    customers["email"] = customers["email"].str.lower().fillna("unknown@example.com") #Fill missing
    customers["signup_date"] = pd.to_datetime(customers["signup_date"], errors="coerce").dt.date #Standardize dates
    customers["active"] = clean_boolean(customers["active"]).fillna(False) #Standardize true/false type strings into native nullable boolean. Makes nulls or unknowns False

    # Products
    products = pd.read_csv(input_dir / "products.csv", dtype=str)
    products = products.dropna(subset=["product_id"]) #Drop record when id is missing
    products = products.apply(lambda col: col.str.strip() if col.dtype == "object" else col) #Strip leading and trailing whitespace
    products = products.drop_duplicates(subset=["product_id"], keep="last") #Keep only last duplicate record

    products["name"] = products["name"].fillna("Unnamed Product") #Fill missing
    products["category"] = products["category"].fillna("Uncategorized") #Fill missing
    products["stock_quantity"] = (pd.to_numeric(products["stock_quantity"], errors="coerce").fillna(0).astype("int64")) #Ensures Integer
    products["unit_price"] = clean_currency(products["unit_price"]).fillna(0.0).astype("float64") #Strip currency symbols/commas and convert to numeric float.  Fill missing.

    # Transactions
    transactions = pd.read_csv(input_dir / "transactions.csv", dtype=str)
    transactions = transactions.dropna(subset=["transaction_id", "customer_id", "product_id"]) #Drop record when any id is missing
    transactions = transactions.apply(lambda col: col.str.strip() if col.dtype == "object" else col) #Strip leading and trailing whitespace
    transactions = transactions.drop_duplicates(subset=["transaction_id"], keep="last") #Keep only last duplicate record

    transactions["timestamp"] = pd.to_datetime(transactions["timestamp"], errors="coerce") #Standardize dates
    transactions = transactions.dropna(subset=["timestamp"]) #Drop records with bad dates
    transactions["quantity"] = (pd.to_numeric(transactions["quantity"], errors="coerce").fillna(0).astype("int64")) #Ensures Integer
    #unit = Unit Price
    transactions["unit"] = clean_currency(transactions["unit"]).fillna(0.0).astype("float64") #Strip currency symbols/commas and convert to numeric float.  Fill missing.
    transactions["total"] = clean_currency(transactions["total"]) #Strip currency symbols/commas and convert to numeric float.

    # Recalculate missing totals from quantity * unit
    missing_total = transactions["total"].isna() #ID missing totals
    transactions.loc[missing_total, "total"] = ( #Filter for records with missing totals
        transactions.loc[missing_total, "quantity"] * transactions.loc[missing_total, "unit"] #Calculate Total from quantity * unit
    )
    transactions["total"] = transactions["total"].round(2).astype("float64") #Rounds all totals to 2 decimal places

    transactions["payment_method"] = transactions["payment_method"].fillna("Unknown") #Fill missing
    transactions["status"] = transactions["status"].fillna("Unknown") #Fill missing

    #TODO: Flip sign on total for status = Refund

    # Persist cleaned staging files as Parquet to preserve exact data types
    cleaned_datasets = {
        "customers": customers,
        "products": products,
        "transactions": transactions,
    }
    for name, df in cleaned_datasets.items():
        save_dataframe(df, staging_dir / f"cleaned_{name}", "parquet")

    return cleaned_datasets

def build_data_marts(staging_dir: Path, marts_dir: Path, output_format: str) -> None:
    """Read cleaned staging data, filter valid sales, and generate aggregated marts."""
    logger.info("Building analytical data marts from staging...")

    customers = pd.read_parquet(staging_dir / "cleaned_customers.parquet")
    products = pd.read_parquet(staging_dir / "cleaned_products.parquet")
    transactions = pd.read_parquet(staging_dir / "cleaned_transactions.parquet")

    # Filter to Completed transactions for revenue/sales metrics
    valid_tx = transactions[transactions["status"] == "Completed"].copy()  #TODO Consider Refunds after totals are fixed above?

    # Customer Summary
    cust_agg = (
        valid_tx.groupby("customer_id", as_index=False)
        .agg(
            total_transactions=("transaction_id", "count"),
            total_amount_spent=("total", "sum"),
            average_transaction_value=("total", "mean"),
        )
    )
    customer_summary = customers[["customer_id", "name", "email", "active"]].merge(
        cust_agg, on="customer_id", how="left"
    )
    customer_summary["total_transactions"] = (
        customer_summary["total_transactions"].fillna(0).astype("int64")
    )
    customer_summary["total_amount_spent"] = (
        customer_summary["total_amount_spent"].fillna(0.0).round(2)
    )
    customer_summary["average_transaction_value"] = (
        customer_summary["average_transaction_value"].fillna(0.0).round(2)
    )
  
    # Product Summary
    prod_agg = (
        valid_tx.groupby("product_id", as_index=False)
        .agg(
            total_units_sold=("quantity", "sum"),
            total_revenue_generated=("total", "sum"),
        )
    )
    product_summary = products[["product_id", "name", "category"]].merge(
        prod_agg, on="product_id", how="left"
    )
    product_summary["total_units_sold"] = (
        product_summary["total_units_sold"].fillna(0).astype("int64")
    )
    product_summary["total_revenue_generated"] = (
        product_summary["total_revenue_generated"].fillna(0.0).round(2)
    )

    # Daily Transactions
    valid_tx["transaction_date"] = valid_tx["timestamp"].dt.date
    daily_transactions = (
        valid_tx.groupby("transaction_date", as_index=False)
        .agg(
            total_transactions=("transaction_id", "count"),
            total_revenue=("total", "sum"),
        )
        .sort_values("transaction_date")
    )
    daily_transactions["total_revenue"] = daily_transactions["total_revenue"].round(2)

    # Export Data Marts
    marts = {
        "customer_summary": customer_summary,
        "product_summary": product_summary,
        "daily_transactions": daily_transactions,
    }
    for name, df in marts.items():
        save_dataframe(df, marts_dir / name, output_format)

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ETL Data Pipeline: Ingest, clean, and aggregate retail datasets."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data"),
        help="Directory containing input CSV files (default: ./data)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Base output directory for staging and data marts (default: ./output)",
    )
    parser.add_argument(
        "--format",
        type=str,
        choices=["csv", "parquet", "json"],
        default="csv",
        help="Export format for the aggregated data marts (csv, parquet, json)",
    )
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    staging_dir = args.output_dir / "staging"
    marts_dir = args.output_dir / "marts"

    ingest_and_clean(args.input_dir, staging_dir)
    build_data_marts(staging_dir, marts_dir, args.format)
    logger.info("Pipeline execution completed successfully.")


if __name__ == "__main__":
    main()
