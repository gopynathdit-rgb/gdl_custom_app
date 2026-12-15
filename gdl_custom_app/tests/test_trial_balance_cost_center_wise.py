# Copyright (c) 2026, GDL and contributors
"""The trial balance split by cost centre.

GDL, 14 Dec 2026, with a spreadsheet of one row per GL account and one column
per cost centre: "Need to show the Total and segregate by cost centers amount."

So the test that matters most is the one that holds the split together: the
cost centre columns of a row always add back up to that row's Total.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from gdl_custom_app.gdl_custom_app.report.trial_balance_cost_center_wise.trial_balance_cost_center_wise import (
	NO_COST_CENTER,
	build_rows,
	center_label,
	carries_anything,
	centers_in_play,
	execute,
	get_columns,
	key_for,
	validate,
)

CURRENCY = "BTN"
HO = "HO - Head Office - GDL"
DOC = "DOC - Dochula - GDL"


def an_entry(account, cost_center=None, debit=0, credit=0):
	return frappe._dict(account=account, cost_center=cost_center, debit=debit, credit=credit)


def report(entries):
	centers = centers_in_play(entries)
	return centers, build_rows(entries, centers, CURRENCY)


class TestHowTheSplitIsMade(IntegrationTestCase):
	def test_an_account_is_one_row_however_many_cost_centres_it_touched(self):
		_, rows = report([
			an_entry("4001", HO, debit=100),
			an_entry("4001", DOC, debit=250),
		])

		self.assertEqual(len(rows), 1)
		self.assertEqual(flt(rows[0]["total"]), 350)

	def test_each_cost_centre_keeps_its_own_amount(self):
		centers, rows = report([
			an_entry("4001", HO, debit=100),
			an_entry("4001", DOC, debit=250),
		])
		row = rows[0]

		self.assertEqual(flt(row[key_for(HO)]), 100)
		self.assertEqual(flt(row[key_for(DOC)]), 250)

	def test_the_cost_centre_columns_add_up_to_the_total(self):
		"""The one promise the report makes."""
		centers, rows = report([
			an_entry("4001", HO, debit=100),
			an_entry("4001", DOC, debit=250),
			an_entry("4001", None, credit=400),
			an_entry("5002", DOC, credit=90),
		])

		for row in rows:
			split = sum(flt(row[center.key]) for center in centers)
			self.assertAlmostEqual(split, flt(row["total"]), places=2, msg=row["account"])

	def test_a_credit_is_carried_as_a_negative(self):
		_, rows = report([an_entry("2001", HO, credit=5_600)])

		self.assertEqual(flt(rows[0]["total"]), -5_600)

	def test_debits_and_credits_on_one_cost_centre_net_off(self):
		_, rows = report([
			an_entry("1101", HO, debit=1_000),
			an_entry("1101", HO, credit=400),
		])

		self.assertEqual(flt(rows[0][key_for(HO)]), 600)

	def test_an_entry_posted_without_a_cost_centre_is_not_lost(self):
		"""63 of GDL's entries carry no cost centre. They get a column of their own,
		because dropping them would stop the row adding up."""
		centers, rows = report([an_entry("1101", None, debit=4_000)])

		self.assertEqual([center.key for center in centers], [NO_COST_CENTER])
		self.assertEqual(flt(rows[0][NO_COST_CENTER]), 4_000)
		self.assertEqual(flt(rows[0]["total"]), 4_000)

	def test_an_account_that_nets_to_nil_across_cost_centres_is_still_shown(self):
		"""The clearing account on GDL's spreadsheet reads 0.00 in Total and carries
		a figure under every cost centre. That row is the point of the report."""
		_, rows = report([
			an_entry("6999999", HO, debit=2_160),
			an_entry("6999999", DOC, credit=2_160),
		])

		self.assertEqual(len(rows), 1)
		self.assertEqual(flt(rows[0]["total"]), 0)

	def test_an_account_with_nothing_anywhere_is_dropped(self):
		_, rows = report([an_entry("7001", HO, debit=0, credit=0)])

		self.assertEqual(rows, [])

	def test_rows_come_out_in_account_order(self):
		_, rows = report([
			an_entry("5002", HO, debit=1),
			an_entry("1101", HO, debit=1),
			an_entry("4001", HO, debit=1),
		])

		self.assertEqual([row["account"] for row in rows], ["1101", "4001", "5002"])


class TestHowTheGridReads(IntegrationTestCase):
	"""GDL's spreadsheet leaves a cell empty where a cost centre has nothing.

	Most accounts touch one or two of the eight columns, so printing nil in
	the rest would bury the figures that are actually there."""

	def test_a_cost_centre_with_nothing_in_it_is_left_empty(self):
		_, rows = report([
			an_entry("4001", HO, debit=100),
			an_entry("4001", DOC, debit=0),
		])

		self.assertIsNone(rows[0][key_for(DOC)])

	def test_a_cost_centre_that_was_used_still_prints(self):
		_, rows = report([an_entry("4001", HO, debit=100)])

		self.assertEqual(flt(rows[0][key_for(HO)]), 100)

	def test_the_total_is_printed_even_when_it_is_nil(self):
		"""The clearing account's 0.00 is the point of that row, not an absence."""
		_, rows = report([
			an_entry("6999999", HO, debit=2_160),
			an_entry("6999999", DOC, credit=2_160),
		])

		self.assertEqual(rows[0]["total"], 0.0)
		self.assertIsNotNone(rows[0]["total"])

	def test_the_heading_is_the_cost_centre_name(self):
		"""Not the code it is filed under, and not the whole docname."""
		center = frappe._dict(cost_center_number="BDG", cost_center_name="Bitdeer Gedu")

		self.assertEqual(center_label(center, "BDG - Bitdeer Gedu - GDL"), "Bitdeer Gedu")

	def test_a_cost_centre_with_no_name_falls_back_to_its_docname(self):
		"""A column nobody can name is a column nobody can use."""
		nameless = frappe._dict(cost_center_number="BDG", cost_center_name=None)

		self.assertEqual(center_label(nameless, "BDG - Bitdeer Gedu - GDL"), "BDG - Bitdeer Gedu - GDL")


class TestTheColumns(IntegrationTestCase):
	def test_the_total_stands_before_the_cost_centres(self):
		centers, _ = report([an_entry("4001", HO, debit=1)])
		columns = get_columns(centers)

		self.assertEqual([column["fieldname"] for column in columns[:3]],
		                 ["account", "account_name", "total"])

	def test_there_is_one_column_for_each_cost_centre_that_was_used(self):
		centers, _ = report([
			an_entry("4001", HO, debit=1),
			an_entry("4001", DOC, debit=1),
			an_entry("5002", HO, debit=1),
		])

		self.assertEqual(len(get_columns(centers)), 5)

	def test_a_cost_centre_with_no_entries_gets_no_column(self):
		centers, _ = report([an_entry("4001", HO, debit=1)])

		self.assertNotIn(key_for(DOC), [center.key for center in centers])

	def test_the_unassigned_column_comes_last(self):
		centers, _ = report([
			an_entry("4001", None, debit=1),
			an_entry("4001", HO, debit=1),
		])

		self.assertEqual(centers[-1].key, NO_COST_CENTER)

	def test_the_account_is_shown_by_its_code(self):
		"""GDL's sheet reads 1101904, not the whole docname."""
		account = frappe.db.get_value("Account", {"account_number": ["!=", ""]},
		                              ["name", "account_number"], as_dict=True)
		if not account:
			self.skipTest("no numbered accounts on this site")
		_, rows = report([an_entry(account.name, HO, debit=100)])

		self.assertEqual(rows[0]["account"], account.account_number)

	def test_every_amount_column_is_a_currency(self):
		centers, _ = report([an_entry("4001", HO, debit=1)])

		for column in get_columns(centers)[2:]:
			self.assertEqual(column["fieldtype"], "Currency", column["fieldname"])


class TestWhatIsRefused(IntegrationTestCase):
	def test_a_company_is_required(self):
		with self.assertRaises(frappe.ValidationError):
			validate(frappe._dict(from_date="2026-01-01", to_date="2026-12-31"))

	def test_a_date_range_is_required(self):
		with self.assertRaises(frappe.ValidationError):
			validate(frappe._dict(company="GreenDigital Limited", from_date="2026-01-01"))

	def test_the_range_has_to_run_forwards(self):
		with self.assertRaises(frappe.ValidationError):
			validate(frappe._dict(company="GreenDigital Limited",
			                      from_date="2026-12-31", to_date="2026-01-01"))


class TestItRuns(IntegrationTestCase):
	def setUp(self):
		self.company = frappe.db.get_value("Company", {}, "name")

	def test_it_runs_on_the_books_as_they_stand(self):
		columns, data = execute({"company": self.company,
		                         "from_date": "2026-01-01", "to_date": "2026-12-31"})

		self.assertTrue(columns)
		for row in data:
			split = sum(flt(row[column["fieldname"]])
			            for column in columns[3:])
			self.assertAlmostEqual(split, flt(row["total"]), places=2, msg=row["account"])

	def test_a_date_range_with_nothing_in_it_comes_back_empty(self):
		_, data = execute({"company": self.company,
		                   "from_date": "1999-01-01", "to_date": "1999-01-31"})

		self.assertEqual(data, [])
