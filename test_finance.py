"""Offline regression tests for Yahoo Finance 1.9 data and MCP output."""

import json
import unittest
from datetime import date
from unittest.mock import patch

import pandas as pd

import yahoo_finance_mcp as server


class FinanceTests(unittest.TestCase):
    def setUp(self):
        ticker = patch.object(server, "make_ticker")
        self.t = ticker.start().return_value
        self.addCleanup(ticker.stop)

    def output(self, tool, **kwargs):
        result = tool("TEST", response_format="json", **kwargs)
        text = result.content[0].text
        self.assertLessEqual(len(text), server.CHARACTER_LIMIT)
        data = json.loads(text)
        self.assertEqual(data, result.structured_content)
        server._OUTPUT_MODELS[tool.__name__].model_validate(data)
        return data

    def test_announcements_without_history(self):
        self.t.dividends = self.t.splits = pd.Series(dtype=float)
        self.t.corporate_actions = pd.DataFrame(
            [
                ["split", float("nan"), "1:2", "Split"],
                ["dividend", 0.5, None, "Dividend"],
            ],
            columns=["Type", "Amount", "Ratio", "Description"],
            index=pd.to_datetime(["2027-01-01", "2027-01-02"]),
        )
        split, dividend = self.output(server.get_dividends_splits)["announcedActions"]
        self.assertEqual(split["ratio"], "1:2")
        self.assertIsNone(split["amount"])
        self.assertEqual(dividend["date"], "2027-01-02")
        self.assertEqual(dividend["amount"], 0.5)
        self.assertIn(
            "Announced actions", server.get_dividends_splits("TEST").content[0].text
        )

    def test_estimate_status_and_periods(self):
        self.t.get_earnings_dates.return_value = pd.DataFrame()
        self.t.earnings = pd.DataFrame(
            {"Revenue": [100], "Earnings": [20]}, index=[2025]
        )
        self.t.quarterly_earnings = pd.DataFrame(
            {"Fiscal Quarter": ["2Q2026"], "Profit Margin": [0.2]}, index=["1Q2026"]
        )
        for flag in (True, False, None):
            self.t.calendar = {
                "Earnings Date": [date(2027, 1, 1)],
                "Is Earnings Date Estimate": flag,
            }
            result = self.output(server.get_earnings)
            self.assertIs(result["isEarningsDateEstimate"], flag)
            self.assertEqual(result["annualEarnings"][0]["earnings"], 20)
            self.assertEqual(result["quarterlyEarnings"][0]["fiscalQuarter"], "2Q2026")
            md = server.get_earnings("TEST").content[0].text
            self.assertEqual("(estimated)" in md, flag is True)
            self.assertEqual("(confirmed)" in md, flag is False)

    def test_statement_frequency(self):
        for attr in ("income_stmt", "balance_sheet", "cashflow"):
            setattr(self.t, attr, pd.DataFrame({pd.Timestamp("2025-12-31"): [10]}))
            setattr(
                self.t,
                "quarterly_" + attr,
                pd.DataFrame({pd.Timestamp("2026-03-31"): [3]}),
            )
        annual = self.output(server.get_financial_statements)
        quarterly = self.output(server.get_financial_statements, frequency="quarterly")
        for key in ("incomeStatement", "balanceSheet", "cashFlow"):
            self.assertIn("2025-12-31", annual[key])
            self.assertIn("2026-03-31", quarterly[key])

    def test_empty_json(self):
        self.t.dividends = self.t.splits = pd.Series(dtype=float)
        self.t.corporate_actions = pd.DataFrame()
        self.assertIn("message", self.output(server.get_dividends_splits))
