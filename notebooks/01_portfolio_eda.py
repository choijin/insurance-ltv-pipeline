# Databricks notebook source
# MAGIC %md
# MAGIC # What does the portfolio reveal about observation and leakage?
# MAGIC Use the aggregate reports from a completed investigation. Select a private
# MAGIC directory containing the CSV reports, or use the repository defaults.

# COMMAND ----------
from pathlib import Path

import pandas as pd

dbutils.widgets.text("profiles_dir", "../docs/profiles")
profiles = Path(dbutils.widgets.get("profiles_dir"))

# COMMAND ----------
# MAGIC %md
# MAGIC ## Where does observation end?
# MAGIC Plot month against starts, due and due_with_next_row. Compare the last
# MAGIC month with new starts to the remaining months of scheduled renewals.

# COMMAND ----------
calendar = pd.read_csv(profiles / "calendar.csv")
display(calendar[["month", "starts", "due", "due_with_next_row", "starts_with_cost"]])

# COMMAND ----------
# MAGIC %md
# MAGIC ## How far into the future do historical rows reach?
# MAGIC A termination after the scheduled end reveals information beyond the
# MAGIC decision date. An excess history count raises a separate timing question.

# COMMAND ----------
quality = pd.read_csv(profiles / "quality.csv")
display(
    quality[
        [
            "start_year",
            "rows",
            "termination_after_due",
            "history_above_first_year_with_later_claim",
        ]
    ]
)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Which fields change as the policy ages?
# MAGIC Look at variation in annual and historical claim counts across the same IDs.

# COMMAND ----------
fields = pd.read_csv(profiles / "fields.csv")
display(
    fields[
        fields.field.isin(
            [
                "Date_lapse",
                "N_claims_year",
                "N_claims_history",
                "R_Claims_history",
                "Seniority",
                "Max_policies",
            ]
        )
    ]
)
