import streamlit as st
import pandas as pd
from pathlib import Path
import glob

st.set_page_config(page_title="Tarang Broadband Dashboard", page_icon="📊", layout="wide")
st.title("Tarang Broadband Dashboard")
st.caption("Ticket volume and SLA performance by date, issue category, and area.")

# Place monthly ticket CSV files in the project's data/ folder.
DATA_DIR = Path(__file__).parent / "data"
TARGET_FILE = DATA_DIR / "TB_tickets_targets.csv"

@st.cache_data
def load_data():
    files = sorted(glob.glob(str(DATA_DIR / "TB_tickets_*.csv")))
    files = [f for f in files if Path(f).name != TARGET_FILE.name]
    if not files:
        raise FileNotFoundError(
            f"No monthly ticket CSV files found in {DATA_DIR}. "
            "Copy TB_tickets_YYYY_MM.csv files into the data folder."
        )
    frames = [pd.read_csv(file) for file in files]
    tickets = pd.concat(frames, ignore_index=True)

    required = {"TICKET_ID", "CREATED", "CLOSED", "ISSUE", "AREA", "STATE", "PLAN"}
    missing = required - set(tickets.columns)
    if missing:
        raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing))}")

    tickets["CREATED"] = pd.to_datetime(
        tickets["CREATED"], dayfirst=True, errors="coerce"
    )
    tickets["CLOSED"] = pd.to_datetime(
        tickets["CLOSED"], dayfirst=True, errors="coerce"
    )
    tickets["ISSUE"] = tickets["ISSUE"].fillna("Unknown").astype(str).str.strip().str.upper()
    tickets["AREA"] = tickets["AREA"].fillna("Unknown").astype(str).str.strip().str.upper()
    tickets["STATE"] = tickets["STATE"].fillna("Unknown").astype(str).str.strip().str.upper()
    tickets["PLAN"] = tickets["PLAN"].fillna("Unknown").astype(str).str.strip().str.upper()

    # Standardize common spelling variants in the source files.
    issue_aliases = {
        "NO INTERNET": "NO INTERNET",
        "INTERNET DOWN": "NO INTERNET",
        "NO CONNECTIVITY": "NO INTERNET",
        "SPEED ISSUE": "SLOW SPEED",
        "LOW SPEED": "SLOW SPEED",
        "LOS / LINK DOWN": "LINK DOWN",
    }
    tickets["CATEGORY"] = tickets["ISSUE"].replace(issue_aliases)

    if TARGET_FILE.exists():
        targets = pd.read_csv(TARGET_FILE)
        targets["ISSUE"] = targets["ISSUE"].astype(str).str.strip().str.upper()
        home_targets = dict(zip(targets["ISSUE"], targets["HOME_HRS"]))
        biz_targets = dict(zip(targets["ISSUE"], targets["BUSINESS_HRS"]))
    else:
        home_targets = {}
        biz_targets = {}

    is_business = tickets["PLAN"].str.contains("BIZ|BUSINESS", regex=True, na=False)
    tickets["SLA_HOURS"] = tickets["CATEGORY"].map(home_targets)
    tickets.loc[is_business, "SLA_HOURS"] = tickets.loc[is_business, "CATEGORY"].map(biz_targets)

    tickets["RESOLUTION_HOURS"] = (
        (tickets["CLOSED"] - tickets["CREATED"]).dt.total_seconds() / 3600
    )
    tickets["SLA_ELIGIBLE"] = (
        tickets["CLOSED"].notna()
        & tickets["CREATED"].notna()
        & tickets["SLA_HOURS"].notna()
        & tickets["RESOLUTION_HOURS"].ge(0)
    )
    tickets["WITHIN_SLA"] = (
        tickets["SLA_ELIGIBLE"]
        & tickets["RESOLUTION_HOURS"].le(tickets["SLA_HOURS"])
    )
    return tickets

try:
    data = load_data()
except Exception as exc:
    st.error(str(exc))
    st.info("Create a data folder beside app.py and copy the monthly ticket CSV files and TB_tickets_targets.csv into it.")
    st.stop()

valid_dates = data["CREATED"].dropna()
if valid_dates.empty:
    st.error("No valid dates found in the CREATED column.")
    st.stop()

min_date = valid_dates.min().date()
max_date = valid_dates.max().date()

st.sidebar.header("Dashboard Filters")

st.sidebar.subheader("Dashboard Filters")


date_range = st.sidebar.date_input(
    "Date range",
    value=(min_date, max_date),
    min_value=min_date,
    max_value=max_date,
    key="date_range"
)

if isinstance(date_range, (tuple, list)):
    if len(date_range) == 2:
        start_date, end_date = date_range
    elif len(date_range) == 1:
        start_date = end_date = date_range[0]
    else:
        start_date = end_date = min_date
else:
    start_date = end_date = date_range

if start_date > end_date:
    st.sidebar.error("Start Date must be before End Date.")
    st.stop()


categories = sorted(data["CATEGORY"].dropna().unique().tolist())
areas = sorted(data["AREA"].dropna().unique().tolist())
selected_categories = st.sidebar.multiselect("Category / issue", categories, default=categories)
selected_areas = st.sidebar.multiselect("Area", areas, default=areas)

filtered = data[
    data["CREATED"].dt.date.between(start_date, end_date)
    & data["CATEGORY"].isin(selected_categories)
    & data["AREA"].isin(selected_areas)
].copy()

eligible = filtered[filtered["SLA_ELIGIBLE"]]
within_count = int(eligible["WITHIN_SLA"].sum())
eligible_count = len(eligible)
sla_pct = (within_count / eligible_count * 100) if eligible_count else 0.0

k1, k2, k3, k4 = st.columns(4)
k1.metric("Tickets in selected period", f"{len(filtered):,}")
k2.metric("Closed / resolved", f"{filtered['CLOSED'].notna().sum():,}")
k3.metric("SLA eligible tickets", f"{eligible_count:,}")
k4.metric("Within SLA", f"{sla_pct:.1f}%", f"{within_count:,} of {eligible_count:,}")

st.subheader("Ranked area performance")
st.caption("Ranked by within-SLA percentage, highest first. Only closed tickets with a defined SLA target are included.")
if eligible.empty:
    st.warning("No closed tickets with a matching SLA target are available for these filters.")
else:
    area_rank = (
        eligible.groupby("AREA", as_index=False)
        .agg(
            Eligible_Tickets=("TICKET_ID", "count"),
            Within_SLA=("WITHIN_SLA", "sum"),
        )
    )
    area_rank["Within_SLA_%"] = (
        area_rank["Within_SLA"] / area_rank["Eligible_Tickets"] * 100
    )
    area_rank = area_rank.sort_values(
        ["Within_SLA_%", "Eligible_Tickets"], ascending=[False, False]
    ).reset_index(drop=True)
    area_rank.insert(0, "Rank", range(1, len(area_rank) + 1))
    st.dataframe(
        area_rank.rename(columns={
            "Eligible_Tickets": "SLA Eligible Tickets",
            "Within_SLA": "Tickets Within SLA",
            "Within_SLA_%": "Within SLA (%)",
        }).style.format({"Within SLA (%)": "{:.1f}%"}),
        use_container_width=True,
        hide_index=True,
    )

st.subheader("Ranked category performance")
if eligible.empty:
    st.info("Category performance will appear when eligible tickets are available.")
else:
    category_rank = (
        eligible.groupby("CATEGORY", as_index=False)
        .agg(
            Eligible_Tickets=("TICKET_ID", "count"),
            Within_SLA=("WITHIN_SLA", "sum"),
        )
    )
    category_rank["Within_SLA_%"] = category_rank["Within_SLA"] / category_rank["Eligible_Tickets"] * 100
    category_rank = category_rank.sort_values(
        ["Within_SLA_%", "Eligible_Tickets"], ascending=[False, False]
    ).reset_index(drop=True)
    category_rank.insert(0, "Rank", range(1, len(category_rank) + 1))
    st.dataframe(
        category_rank.rename(columns={
            "Eligible_Tickets": "SLA Eligible Tickets",
            "Within_SLA": "Tickets Within SLA",
            "Within_SLA_%": "Within SLA (%)",
        }).style.format({"Within SLA (%)": "{:.1f}%"}),
        use_container_width=True,
        hide_index=True,
    )

st.subheader("Daily ticket trend")
daily = (
    filtered.dropna(subset=["CREATED"])
    .assign(Day=lambda frame: frame["CREATED"].dt.date)
    .groupby("Day")
    .size()
    .rename("Tickets")
    .reset_index()
)
if daily.empty:
    st.warning("No ticket trend data is available for these filters.")
else:
    st.line_chart(daily.set_index("Day")["Tickets"])

st.caption("Daily trend counts tickets by creation date. Names, phone numbers, and customer IDs are not displayed.")
