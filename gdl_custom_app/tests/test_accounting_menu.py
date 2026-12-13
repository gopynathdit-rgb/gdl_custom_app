# Copyright (c) 2026, GDL and contributors
"""The Ledger Report's place in the Accounts Reports menu.

GDL, 13 Dec 2026: "in the server i need ledger report under account module
report menu". The report's module stays Gdl Custom App, because that is where
its code is; the workspace link is what puts it in front of Accounts.
"""

import frappe
from frappe.tests import IntegrationTestCase

from gdl_custom_app.utils.accounting_menu import (
	AFTER,
	CARD,
	REPORT,
	WORKSPACE,
	add_ledger_report_link,
)


def financial_statements():
	"""The labels under the Financial Statements card, in order, and its count."""
	workspace = frappe.get_doc("Workspace", WORKSPACE)
	labels, count, inside = [], None, False
	for link in workspace.links:
		if link.type == "Card Break":
			if inside:
				break
			inside = link.label == CARD
			if inside:
				count = link.link_count
		elif inside:
			labels.append(link.link_to)
	return labels, count


class TestTheAccountsReportsMenu(IntegrationTestCase):
	def setUp(self):
		"""Start from a workspace that has never had the link.

		The card break counts its own children, so taking the row out without
		taking one off the count leaves a baseline that is already wrong -
		and every assertion about the count then measures that instead.
		"""
		frappe.set_user("Administrator")
		workspace = frappe.get_doc("Workspace", WORKSPACE)
		card = next(
			(r for r in workspace.links if r.type == "Card Break" and r.label == CARD), None
		)
		for row in list(workspace.links):
			if row.link_to == REPORT:
				workspace.links.remove(row)
				if card:
					card.link_count = (card.link_count or 1) - 1
		workspace.save(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_cache()

	def test_it_lands_in_the_financial_statements_card(self):
		add_ledger_report_link()
		labels, _count = financial_statements()
		self.assertIn(REPORT, labels)

	def test_it_sits_next_to_the_general_ledger(self):
		"""The report people reach for first, and the one this reads beside."""
		add_ledger_report_link()
		labels, _count = financial_statements()
		self.assertEqual(labels[labels.index(AFTER) + 1], REPORT)

	def test_the_card_counts_the_new_link(self):
		"""The menu is built from link_count. Leave it behind and the last
		report of the card silently drops off the list."""
		before_labels, before_count = financial_statements()
		add_ledger_report_link()
		after_labels, after_count = financial_statements()

		self.assertEqual(after_count, before_count + 1)
		self.assertEqual(len(after_labels), len(before_labels) + 1)

	def test_running_it_again_adds_nothing(self):
		"""It runs after every migrate, so it has to be a no-op once done."""
		add_ledger_report_link()
		add_ledger_report_link()
		add_ledger_report_link()

		labels, count = financial_statements()
		self.assertEqual(labels.count(REPORT), 1)
		self.assertEqual(count, len(labels))

	def test_the_other_reports_keep_their_order(self):
		before, _ = financial_statements()
		add_ledger_report_link()
		after, _ = financial_statements()
		self.assertEqual([x for x in after if x != REPORT], before)

	def test_it_is_marked_as_a_query_report(self):
		"""Without this the link opens a list view of a doctype that is not
		there, instead of running the report."""
		add_ledger_report_link()
		row = next(r for r in frappe.get_doc("Workspace", WORKSPACE).links if r.link_to == REPORT)
		self.assertEqual(row.link_type, "Report")
		self.assertTrue(row.is_query_report)
