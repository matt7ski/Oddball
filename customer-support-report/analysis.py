import pandas as pd


def run_analysis():
    report = pd.read_csv("output/reports/support_report.csv")
    interactions = pd.read_csv("output/state/interactions.csv")

    # 1. Total interactions handled by each contact center in Q1 2025
    q1_report = report[report["month"].isin(["2025-01", "2025-02", "2025-03"])]
    q1_by_center = (
        q1_report.groupby("contact_center_name", as_index=False)["total_interactions"]
        .sum()
        .sort_values("total_interactions", ascending=False)
    )
    print("=== 1. Total Interactions by Contact Center (Q1 2025) ===")
    print(q1_by_center.to_string(index=False), "\n")

    # 2. Month (Jan, Feb, or Mar) with the highest total interaction volume
    monthly_volume = (
        q1_report.groupby("month", as_index=False)["total_interactions"]
        .sum()
        .sort_values("total_interactions", ascending=False)
    )
    print("=== 2. Monthly Interaction Volume ===")
    print(monthly_volume.to_string(index=False), "\n")

    # 3. Contact center with the longest average phone call duration
    center_calls = (
        q1_report.groupby("contact_center_name", as_index=False)
        .agg(
            total_calls=("total_calls", "sum"),
            total_call_duration=("total_call_duration", "sum"),
        )
    )
    center_calls["avg_call_duration_minutes"] = (
        center_calls["total_call_duration"] / center_calls["total_calls"]
    ).round(2)
    center_calls = center_calls.sort_values("avg_call_duration_minutes", ascending=False)

    print("=== 3. Average Phone Call Duration by Contact Center ===")
    print(center_calls.to_string(index=False), "\n")

    # Diagnostic breakdown from interactions state table
    phone_df = interactions[interactions["channel"].str.lower() == "phone"].copy()
    for col in ["interaction_start", "agent_resolution_timestamp", "interaction_end"]:
        phone_df[col] = pd.to_datetime(phone_df[col], utc=True)

    phone_df["active_handle_mins"] = (
        phone_df["agent_resolution_timestamp"] - phone_df["interaction_start"]
    ).dt.total_seconds() / 60.0
    phone_df["post_resolution_mins"] = (
        phone_df["interaction_end"] - phone_df["agent_resolution_timestamp"]
    ).dt.total_seconds() / 60.0

    diagnostics = (
        phone_df.groupby("contact_center_id", as_index=False)
        .agg(
            avg_reported_duration=("call_duration_minutes", "mean"),
            avg_active_handle=("active_handle_mins", "mean"),
            avg_post_resolution=("post_resolution_mins", "mean"),
            avg_satisfaction=("satisfaction_rating", "mean"),
        )
        .round(2)
    )
    print("=== Diagnostic Breakdown by Contact Center ID ===")
    print(diagnostics.to_string(index=False))


if __name__ == "__main__":
    run_analysis()
