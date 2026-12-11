# Copyright (c) 2026, GDL and contributors
"""The two-currency ledger.

GDL, 11 Dec 2026, with an SAP FBL3N extract for GL account 1103100 BTC: "we
need both the currencies. If the transaction was done in BTN, u need to get
the exchange rate of that date and show there. For usd, it will show the
exchange amount already."

The whole of the report turns on that distinction, so most of what is held
here is which of the two routes a given entry takes, and what is shown when
neither can produce a figure.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, nowdate

from gdl_custom_app.btc.exchange import get_rate_on_or_before
from gdl_custom_app.gdl_custom_app.report.ledger_report.ledger_report import (
	RATE_FROM_DOCUMENT,
	RATE_FROM_MASTER,
	RATE_MISSING,
	RateBook,
	as_line,
	implied_rate,
	execute,
	second_amount,
	total_line,
)

USD, BTN = "USD", "BTN"


def a_rate(date, rate, from_currency=USD, to_currency=BTN, **flags):
	doc = frappe.get_doc({
		"doctype": "Currency Exchange", "date": date,
		"from_currency": from_currency, "to_currency": to_currency,
		"exchange_rate": rate,
		"for_buying": flags.get("for_buying", 1),
		"for_selling": flags.get("for_selling", 1),
	})
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc


def an_entry(**values):
	"""A GL Entry as the report reads it, without posting one."""
	row = frappe._dict({
		"posting_date": getdate(nowdate()), "transaction_date": None,
		"account": "Some Account", "cost_center": None,
		"voucher_type": "Journal Entry", "voucher_no": "JV-0001",
		"against_voucher": None, "remarks": "test",
		"debit": 0.0, "credit": 0.0,
		"account_currency": BTN,
		"debit_in_account_currency": 0.0, "credit_in_account_currency": 0.0,
		"transaction_currency": BTN, "transaction_exchange_rate": 1.0,
		"debit_in_transaction_currency": 0.0, "credit_in_transaction_currency": 0.0,
	})
	row.update(values)
	return row


class Rates(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete("Currency Exchange", {"from_currency": USD, "to_currency": BTN})

	def tearDown(self):
		frappe.db.rollback()


class TestTheNearestRate(Rates):
	def test_a_rate_on_the_day_is_used(self):
		a_rate("2026-06-30", 90)
		rate, when = get_rate_on_or_before(USD, BTN, "2026-06-30")
		self.assertEqual(flt(rate), 90)
		self.assertEqual(getdate(when), getdate("2026-06-30"))

	def test_a_later_rate_is_never_reached_back_for(self):
		"""GDL, 11 Dec 2026: "use last rate on or before posting date".

		A rate published after the posting was not knowable on the day, so
		a June entry is left unvalued rather than dressed in an October
		rate. The report marks the cell; it does not invent a figure."""
		a_rate("2026-10-01", 94.9)
		self.assertEqual(get_rate_on_or_before(USD, BTN, "2026-06-30"), (0.0, None))

	def test_the_most_recent_earlier_rate_wins(self):
		a_rate("2026-01-01", 80)
		a_rate("2026-10-01", 94.9)

		rate, when = get_rate_on_or_before(USD, BTN, "2026-09-01")
		self.assertEqual(flt(rate), 80, "the October rate is still in the future")
		self.assertEqual(getdate(when), getdate("2026-01-01"))

		rate, _when = get_rate_on_or_before(USD, BTN, "2026-10-02")
		self.assertEqual(flt(rate), 94.9)

	def test_a_stale_rate_still_reports_its_own_date(self):
		"""Nine months old and used anyway - which is correct, and which the
		Rate Date column is there to disclose."""
		a_rate("2026-01-01", 80)
		rate, when = get_rate_on_or_before(USD, BTN, "2026-10-01")
		self.assertEqual(flt(rate), 80)
		self.assertEqual(getdate(when), getdate("2026-01-01"))

	def test_an_empty_master_gives_nothing_rather_than_a_guess(self):
		self.assertEqual(get_rate_on_or_before(USD, BTN, "2026-06-30"), (0.0, None))

	def test_the_same_currency_is_one_to_one(self):
		rate, _when = get_rate_on_or_before(BTN, BTN, "2026-06-30")
		self.assertEqual(flt(rate), 1)

	def test_a_side_is_honoured(self):
		"""GDL has both, 94.90 and 97.85, on one date - about 3% apart."""
		a_rate("2026-10-01", 94.9, for_buying=1, for_selling=0)
		a_rate("2026-10-01", 97.85, for_buying=0, for_selling=1)

		buying, _d = get_rate_on_or_before(USD, BTN, "2026-10-01", "for_buying")
		selling, _d = get_rate_on_or_before(USD, BTN, "2026-10-01", "for_selling")
		self.assertEqual(flt(buying), 94.9)
		self.assertEqual(flt(selling), 97.85)


class TestWhichRouteAnEntryTakes(Rates):
	def rates(self, basis=None):
		return RateBook(USD, BTN, basis)

	def test_an_entry_raised_in_usd_is_read_not_converted(self):
		"""The amount and the rate are both already on the entry. Working
		either out again would quietly disagree with the document."""
		row = an_entry(debit=9600, transaction_currency=USD,
		               debit_in_transaction_currency=100,
		               transaction_exchange_rate=96)
		out = second_amount(row, 9600, USD, self.rates())

		self.assertEqual(flt(out["amount_2"]), 100)
		self.assertEqual(flt(out["exchange_rate"]), 96)
		self.assertEqual(out["rate_source"], RATE_FROM_DOCUMENT)

	def test_a_usd_account_posted_through_another_currency(self):
		row = an_entry(debit=9600, account_currency=USD,
		               debit_in_account_currency=100, transaction_currency=BTN)
		out = second_amount(row, 9600, USD, self.rates())

		self.assertEqual(flt(out["amount_2"]), 100)
		self.assertEqual(flt(out["exchange_rate"]), 96)
		self.assertEqual(out["rate_source"], RATE_FROM_DOCUMENT)

	def test_an_entry_raised_in_btn_is_valued_from_the_master(self):
		a_rate("2026-06-30", 96)
		row = an_entry(debit=9600, posting_date=getdate("2026-10-01"))
		out = second_amount(row, 9600, USD, self.rates())

		self.assertEqual(flt(out["amount_2"]), 100)
		self.assertEqual(flt(out["exchange_rate"]), 96)
		self.assertEqual(out["rate_source"], RATE_FROM_MASTER)

	def test_the_date_the_rate_came_from_is_carried_back(self):
		"""Four months stale on an October posting. The column is what stops
		that being read as a same-day rate."""
		a_rate("2026-06-30", 96)
		row = an_entry(debit=9600, posting_date=getdate("2026-10-31"))
		out = second_amount(row, 9600, USD, self.rates())
		self.assertEqual(getdate(out["rate_date"]), getdate("2026-06-30"))

	def test_a_posting_older_than_every_rate_is_left_unvalued(self):
		a_rate("2026-10-01", 96)
		row = an_entry(debit=9600, posting_date=getdate("2026-06-30"))
		out = second_amount(row, 9600, USD, self.rates())

		self.assertIsNone(out["amount_2"], "an October rate was reached back for")
		self.assertEqual(out["rate_source"], RATE_MISSING)

	def test_no_rate_at_all_leaves_the_cell_empty_and_says_so(self):
		row = an_entry(debit=9600)
		out = second_amount(row, 9600, USD, self.rates())

		self.assertIsNone(out["amount_2"], "a figure was invented with no rate behind it")
		self.assertEqual(out["rate_source"], RATE_MISSING)

	def test_a_credit_carries_through_negative(self):
		a_rate("2026-06-30", 96)
		row = an_entry(credit=9600, posting_date=getdate("2026-10-01"))
		out = second_amount(row, -9600, USD, self.rates())
		self.assertEqual(flt(out["amount_2"]), -100)


class TestTheLine(Rates):
	def test_a_debit_is_posting_key_40_and_a_credit_50(self):
		rates = RateBook(USD, BTN)
		debit = as_line(an_entry(debit=100), BTN, USD, rates)
		credit = as_line(an_entry(credit=100), BTN, USD, rates)

		self.assertEqual(debit["posting_key"], "40")
		self.assertEqual(credit["posting_key"], "50")

	def test_the_amount_is_signed(self):
		rates = RateBook(USD, BTN)
		self.assertEqual(flt(as_line(an_entry(debit=100), BTN, USD, rates)["amount"]), 100)
		self.assertEqual(flt(as_line(an_entry(credit=100), BTN, USD, rates)["amount"]), -100)

	def test_both_currency_codes_are_on_every_line(self):
		"""The extract GDL works from names the currency beside each amount,
		because the two columns are not interchangeable at a glance."""
		line = as_line(an_entry(debit=100), BTN, USD, RateBook(USD, BTN))
		self.assertEqual(line["local_currency"], BTN)
		self.assertEqual(line["currency_2"], USD)


class TestTheTotal(IntegrationTestCase):
	def lines(self):
		return [
			{"amount": 96, "amount_2": 1},
			{"amount": -192, "amount_2": -2},
			{"amount": 288, "amount_2": None},
		]

	def test_both_columns_are_summed_signed(self):
		total = total_line(self.lines(), BTN, USD)
		self.assertEqual(flt(total["amount"]), 192)

	def test_a_line_with_no_rate_is_left_out_of_the_second_column(self):
		"""Not treated as zero. It is unknown, and a total that swallows it
		reads as though it were counted."""
		total = total_line(self.lines(), BTN, USD)
		self.assertEqual(flt(total["amount_2"]), -1)

	def test_no_rate_is_shown_on_it(self):
		"""Averaging the rates of a hundred postings values nothing."""
		self.assertIsNone(total_line(self.lines(), BTN, USD).get("exchange_rate"))


class TestItRuns(IntegrationTestCase):
	def test_the_report_returns_columns_against_the_real_ledger(self):
		company = frappe.db.get_value("Company", {}, "name")
		if not company:
			self.skipTest("no company on this site")

		columns, data = execute({
			"company": company,
			"from_date": add_days(nowdate(), -3650),
			"to_date": nowdate(),
			"second_currency": USD,
		})
		names = [c["fieldname"] for c in columns]
		for expected in ("posting_date", "voucher_no", "posting_key",
		                 "amount", "local_currency", "amount_2", "currency_2",
		                 "exchange_rate", "rate_date", "rate_source", "remarks"):
			self.assertIn(expected, names)
		self.assertIsInstance(data, list)

	def test_the_last_line_is_the_total_when_there_is_anything_to_total(self):
		company = frappe.db.get_value("Company", {}, "name")
		if not company:
			self.skipTest("no company on this site")

		_columns, data = execute({
			"company": company,
			"from_date": add_days(nowdate(), -3650),
			"to_date": nowdate(),
			"second_currency": USD,
		})
		if not data:
			self.skipTest("no ledger entries on this site")
		self.assertEqual(data[-1]["remarks"], "Total")


class TestARateThatContradictsItsOwnAmounts(Rates):
	"""GDL's ledger, 11 Dec 2026, restored from production.

	ACC-PAY-2026-00008 posts 65,000 USD against 6,500,000 BTN, and the
	creditor leg of it stores transaction_exchange_rate = 1. Three entries
	on that ledger do the same. The amounts are right; ERPNext simply does
	not fill the rate on every leg of a voucher.

	A report that printed 6,500,000 and 65,000 beside a rate of 1.0000 would
	be publishing a contradiction, so the rate is taken from the amounts.
	"""

	def test_the_rate_comes_from_the_amounts_not_the_stored_field(self):
		row = an_entry(debit=6_500_000, transaction_currency=USD,
		               debit_in_transaction_currency=65_000,
		               transaction_exchange_rate=1)
		out = second_amount(row, 6_500_000, USD, RateBook(USD, BTN))

		self.assertEqual(flt(out["amount_2"]), 65_000)
		self.assertEqual(flt(out["exchange_rate"]), 100)

	def test_a_credit_leg_still_shows_a_positive_rate(self):
		row = an_entry(credit=6_500_000, transaction_currency=USD,
		               credit_in_transaction_currency=65_000,
		               transaction_exchange_rate=100)
		out = second_amount(row, -6_500_000, USD, RateBook(USD, BTN))

		self.assertEqual(flt(out["amount_2"]), -65_000)
		self.assertEqual(flt(out["exchange_rate"]), 100, "a rate is never negative")

	def test_the_stored_rate_is_used_when_there_is_nothing_to_divide(self):
		"""A nil line still names the rate it was posted at."""
		self.assertEqual(flt(implied_rate(0, 0, 97.85)), 97.85)

	def test_the_derived_rate_explains_the_two_columns(self):
		for btn, usd in ((9600, 100), (-9600, -100), (236.25, 2.36)):
			with self.subTest(btn=btn):
				rate = implied_rate(btn, usd, 0)
				self.assertAlmostEqual(abs(btn) / rate, abs(usd), places=2)
