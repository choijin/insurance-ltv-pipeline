# Databricks notebook source
# MAGIC %md
# MAGIC # How sensitive is the renewal cohort?
# MAGIC Explore the results of the study's existing scenarios. The counts are
# MAGIC evidence about observation and selection.

# COMMAND ----------
from pathlib import Path

import pandas as pd

dbutils.widgets.text("profiles_dir", "../docs/profiles")
profiles = Path(dbutils.widgets.get("profiles_dir"))
sensitivity = pd.read_csv(profiles / "sensitivity.csv")

# COMMAND ----------
# MAGIC %md
# MAGIC ## Vary the end of the observation window
# MAGIC Compare the number of terms at the renewal boundary to the number
# MAGIC with incomplete follow-up for each scheduled year.

# COMMAND ----------
observation_windows = sensitivity.scenario.isin(["sep", "base", "nov", "dec"])
display(
    sensitivity.loc[
        observation_windows,
        ["cutoff", "due_year", "at_boundary", "right_censored", "ambiguous"],
    ]
)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Vary the evidence required for continuation
# MAGIC Which assumption changes the eligible population most in each year?

# COMMAND ----------
evidence_rules = sensitivity.scenario.isin(
    ["base", "dated_only", "scheduled_span", "stub_only"]
)
display(
    sensitivity.loc[
        evidence_rules,
        ["scenario", "due_year", "confirmed_renewal", "confirmed_exit", "at_boundary"],
    ]
)
