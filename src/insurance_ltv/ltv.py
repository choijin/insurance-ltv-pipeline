"""End-of-year discounted underwriting value for explicit annual scenarios."""

from collections.abc import Iterable


def projected_value(
    terms: Iterable[tuple[float, float, float, float, float]],
    discount: float = 0.05,
) -> float:
    """Discount margins using cumulative probability of entering each term.

    Each term supplies conditional entry probability, conditional years covered,
    annual premium, annual pure premium and annual proportional expenses.
    """
    if discount < 0:
        raise ValueError("Use a nonnegative discount rate")

    entry_probability = 1.0
    total_value = 0.0
    for year, term in enumerate(terms, start=1):
        conditional_entry, covered_years, premium, pure_premium, expenses = term
        if not (0 <= conditional_entry <= 1 and 0 <= covered_years <= 1):
            raise ValueError("Invalid probability or annual exposure")
        entry_probability *= conditional_entry
        annual_margin = premium - pure_premium - expenses
        total_value += (
            entry_probability * covered_years * annual_margin / (1 + discount) ** year
        )
    return total_value
