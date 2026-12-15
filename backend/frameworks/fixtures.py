"""Canned research data and the one search tool both framework runs share.

The numbers are illustrative (the same stand-in style as the demo recording), so a result here shows the wiring, never a market fact.
"""
from __future__ import annotations

FACTS: dict[str, dict[str, str]] = {
    "Shopify": {
        "positioning": "hosted store builder with a large app marketplace",
        "pricing": "Basic plan from 29 dollars a month",
        "strength": "checkout and app ecosystem",
        "weakness": "transaction fees when third-party gateways are used",
    },
    "BigCommerce": {
        "positioning": "hosted store builder aimed at larger catalogues",
        "pricing": "Standard plan from 39 dollars a month",
        "strength": "built-in B2B and multi-currency features",
        "weakness": "smaller theme and app marketplace",
    },
}

QUERY = "Compare Shopify vs BigCommerce"
COMPANIES = ["Shopify", "BigCommerce"]


class NoResults(Exception):
    """The search found nothing for a company (the failure path both frameworks must survive)."""


def search_company(company: str) -> str:
    """Return the canned findings for one company as labelled lines, or raise NoResults."""
    facts = FACTS.get(company)
    if facts is None:
        raise NoResults(f"No results for {company}")
    return "\n".join(f"{company} | {key}: {value}" for key, value in facts.items())


def findings_block(companies: list[str]) -> str:
    """Findings text for several companies; a company with no data gets a visible gap line instead of being dropped."""
    lines = []
    for company in companies:
        try:
            lines.append(search_company(company))
        except NoResults:
            lines.append(f"{company} | gap: no results found")
    return "\n".join(lines)


def pricing_lines(findings: str) -> list[str]:
    """The pricing line of each company in a findings block."""
    out = []
    for line in findings.splitlines():
        head, _, rest = line.partition(" | ")
        if rest.startswith("pricing:"):
            out.append(f"{head}: {rest.removeprefix('pricing:').strip()}")
    return out


def gap_companies(findings: str) -> list[str]:
    """Companies the research could not find anything for."""
    return [line.split(" | ")[0] for line in findings.splitlines() if " | gap:" in line]
