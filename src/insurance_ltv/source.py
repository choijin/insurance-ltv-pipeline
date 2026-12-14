"""Read the pinned V2 extract. Keep raw strings available for missingness checks."""

from pathlib import Path

import pandas as pd

from .fetch import verify

PORTFOLIO = "Motor vehicle insurance data.csv"
EXPECTED_ROWS = 105_555
EXPECTED_IDS = 53_502
COLUMNS = [
    "ID",
    "Date_start_contract",
    "Date_last_renewal",
    "Date_next_renewal",
    "Date_birth",
    "Date_driving_licence",
    "Distribution_channel",
    "Seniority",
    "Policies_in_force",
    "Max_policies",
    "Max_products",
    "Lapse",
    "Date_lapse",
    "Payment",
    "Premium",
    "Cost_claims_year",
    "N_claims_year",
    "N_claims_history",
    "R_Claims_history",
    "Type_risk",
    "Area",
    "Second_driver",
    "Year_matriculation",
    "Power",
    "Cylinder_capacity",
    "Value_vehicle",
    "N_doors",
    "Type_fuel",
    "Length",
    "Weight",
]
DATES = [name for name in COLUMNS if name.startswith("Date_")]
KEY = ["ID", "Date_last_renewal"]


def read_raw(data_dir: Path = Path("data")) -> pd.DataFrame:
    verify(data_dir)
    return pd.read_csv(Path(data_dir) / PORTFOLIO, sep=";", dtype=str, na_filter=False)


def validate_portfolio_size(portfolio: pd.DataFrame) -> None:
    """Apply the published V2 controls only when reading a complete extract."""
    if (
        portfolio.shape != (EXPECTED_ROWS, len(COLUMNS))
        or portfolio.ID.nunique() != EXPECTED_IDS
    ):
        raise ValueError("V2 portfolio control totals failed")


def parse_portfolio(raw: pd.DataFrame) -> pd.DataFrame:
    if list(raw.columns) != COLUMNS:
        raise ValueError("Unexpected V2 portfolio header")
    data = raw.replace({"": None, "NA": None})
    for column in DATES:
        present = data[column].dropna()
        if not present.str.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}").all():
            raise ValueError(f"Expected dd/MM/yyyy in {column}")
        data[column] = pd.to_datetime(data[column], format="%d/%m/%Y", errors="raise")
    for column in data.columns.difference([*DATES, "Type_fuel"]):
        data[column] = pd.to_numeric(data[column], errors="raise")
    required = [*KEY, "Date_next_renewal", "Date_start_contract", "Lapse"]
    if data[required].isna().any().any() or data.duplicated(KEY).any():
        raise ValueError("Missing contract fields or duplicate ID and term start")
    return data.sort_values(KEY, ignore_index=True)
