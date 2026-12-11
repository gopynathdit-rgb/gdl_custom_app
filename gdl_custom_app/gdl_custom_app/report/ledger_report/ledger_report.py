# Copyright (c) 2026, GDL and contributors
"""The general ledger in two currencies at once.

GDL, 11 Dec 2026, with an SAP FBL3N extract for GL account 1103100 BTC:
"Its part of General Ledger, but we need both the currencies. If the
transaction was done in BTN, u need to get the exchange rate of that date and
show there. For usd, it will show the exchange amount already."

Which is exactly the shape of the data. A GL Entry already carries the figure
twice over - `debit`/`credit` in the company's own currency, and
`debit_in_transaction_currency`/`credit_in_transaction_currency` in whatever
currency the document was raised in, with the rate that was used beside them.
An entry raised in USD therefore needs no conversion at all: the second column
is read, not calculated, and the rate shown is the one the accountant actually
posted at.

Only an entry raised in BTN has to be valued, and that is the one place this
report does arithmetic. The rate comes from Currency Exchange: the last one dated on or before the
posting date, which is the convention GDL asked for on 11 Dec 2026 after
seeing a 3 Nov posting valued at a 4 Nov rate. A rate published after the
fact was not knowable on the day. The date the rate actually came from is
shown in its own column, because the last rate on or before a date can be
weeks old, and a stale valuation should say so rather than look current.
Where no rate precedes the posting at all the cell is left empty and marked,
never filled from a later rate.

The SAP columns with no ERPNext equivalent - Business Area, Tax code,
Clearing Document, the cleared/open symbol - are left out rather than faked.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from gdl_custom_app.btc.exchange import get_rate_on_or_before

# SAP posting keys, which GDL reads off this report out of habit: 40 is the
# debit side of a G/L posting, 50 the credit side.
DEBIT_KEY = "40"
CREDIT_KEY = "50"

RATE_FROM_DOCUMENT = "Document"
RATE_FROM_MASTER = "Currency Exchange"
RATE_MISSING = "No rate"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	company_currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	second = filters.second_currency or "USD"

	rows = get_entries(filters)
	rates = RateBook(second, company_currency, filters.rate_basis)
	data = [as_line(row, company_currency, second, rates) for row in rows]

	if data:
		data.append(total_line(data, company_currency, second))

	return get_columns(company_currency, second), data


def get_entries(filters):
	conditions = {
		"company": filters.company,
		"posting_date": ("between", [filters.from_date, filters.to_date]),
		"is_cancelled": 0,
	}
	if filters.account:
		conditions["account"] = filters.account
	if filters.cost_center:
		conditions["cost_center"] = filters.cost_center

	return frappe.get_all(
		"GL Entry",
		filters=conditions,
		fields=[
			"posting_date", "transaction_date", "account", "cost_center",
			"voucher_type", "voucher_no", "against_voucher", "remarks",
			"debit", "credit",
			"account_currency", "debit_in_account_currency", "credit_in_account_currency",
			"transaction_currency", "transaction_exchange_rate",
			"debit_in_transaction_currency", "credit_in_transaction_currency",
		],
		order_by="posting_date, voucher_no, creation",
	)


class RateBook:
	"""One lookup per date, however many entries share it.

	A month of postings is a handful of distinct dates against thousands of
	rows, and Currency Exchange does not change while a report runs.
	"""

	def __init__(self, second_currency, company_currency, basis=None):
		self.second = second_currency
		self.company = company_currency
		self.side = {"Buying": "for_buying", "Selling": "for_selling"}.get(basis)
		self._seen = {}

	def on(self, posting_date):
		key = getdate(posting_date)
		if key not in self._seen:
			self._seen[key] = get_rate_on_or_before(self.second, self.company, key, self.side)
		return self._seen[key]


def as_line(row, company_currency, second, rates):
	amount = flt(row.debit) - flt(row.credit)
	line = {
		"posting_date": row.posting_date,
		"document_date": row.transaction_date,
		"voucher_type": row.voucher_type,
		"voucher_no": row.voucher_no,
		"posting_key": DEBIT_KEY if flt(row.debit) else CREDIT_KEY,
		"account": row.account,
		"cost_center": row.cost_center,
		"assignment": row.against_voucher,
		"amount": amount,
		"local_currency": company_currency,
		"currency_2": second,
		"remarks": row.remarks,
	}
	line.update(second_amount(row, amount, second, rates))
	return line


def second_amount(row, amount, second, rates):
	"""The second-currency figure, read where it exists and valued where it does not."""

	# Raised in that currency. The amount and the rate are both already on the
	# entry; recomputing either would quietly disagree with the document.
	if row.transaction_currency == second:
		in_txn = flt(row.debit_in_transaction_currency) - flt(row.credit_in_transaction_currency)
		return {
			"amount_2": in_txn,
			"exchange_rate": implied_rate(amount, in_txn, row.transaction_exchange_rate),
			"rate_date": row.posting_date,
			"rate_source": RATE_FROM_DOCUMENT,
		}

	# A foreign-currency ACCOUNT, posted through some other document currency.
	# The account-currency columns are the same figure by another route.
	if row.account_currency == second:
		in_account = flt(row.debit_in_account_currency) - flt(row.credit_in_account_currency)
		return {
			"amount_2": in_account,
			"exchange_rate": implied_rate(amount, in_account, 0),
			"rate_date": row.posting_date,
			"rate_source": RATE_FROM_DOCUMENT,
		}

	# Raised in the company's own currency. This is the only line that is
	# valued rather than read.
	rate, rate_date = rates.on(row.posting_date)
	if not rate:
		return {
			"amount_2": None,
			"exchange_rate": 0.0,
			"rate_date": None,
			"rate_source": RATE_MISSING,
		}
	return {
		"amount_2": flt(amount / rate),
		"exchange_rate": rate,
		"rate_date": rate_date,
		"rate_source": RATE_FROM_MASTER,
	}


def implied_rate(amount, amount_2, stored):
	"""The rate that actually explains the two amounts printed on the line.

	ERPNext does not reliably fill transaction_exchange_rate on every leg of
	a voucher. On GDL's own ledger three entries carry 65,000 USD against
	6,500,000 BTN with a stored rate of 1 - the amounts are right and the
	rate is not. Since the two figures sit side by side in the report, the
	rate between them is the only one that can be read as true, so it is
	derived rather than trusted. The stored rate is used only when there is
	nothing to divide.
	"""
	if amount_2:
		return flt(abs(amount) / abs(amount_2))
	return flt(stored)


def total_line(data, company_currency, second):
	"""Both columns summed, signed, as the bottom line of GDL's own extract.

	The rate is deliberately absent. Averaging the rates of a hundred
	postings produces a number that values nothing.
	"""
	return {
		"remarks": _("Total"),
		"amount": sum(flt(d["amount"]) for d in data),
		"amount_2": sum(flt(d["amount_2"]) for d in data if d["amount_2"] is not None),
		"local_currency": company_currency,
		"currency_2": second,
	}


def get_columns(company_currency, second):
	return [
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "document_date", "label": _("Document Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "voucher_type", "label": _("Document Type"), "fieldtype": "Link",
		 "options": "DocType", "width": 150},
		{"fieldname": "voucher_no", "label": _("Document Number"), "fieldtype": "Dynamic Link",
		 "options": "voucher_type", "width": 170},
		{"fieldname": "posting_key", "label": _("Posting Key"), "fieldtype": "Data", "width": 90},
		{"fieldname": "account", "label": _("GL Account"), "fieldtype": "Link",
		 "options": "Account", "width": 220},
		{"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link",
		 "options": "Cost Center", "width": 150},
		{"fieldname": "assignment", "label": _("Assignment"), "fieldtype": "Data", "width": 150},
		{"fieldname": "amount_2", "label": _("Amount in Loc. Curr. 2"), "fieldtype": "Currency",
		 "options": "currency_2", "width": 150},
		{"fieldname": "currency_2", "label": _("Local Currency 2"), "fieldtype": "Link",
		 "options": "Currency", "width": 110},
		{"fieldname": "amount", "label": _("Amount in Local Currency"), "fieldtype": "Currency",
		 "options": "local_currency", "width": 170},
		{"fieldname": "local_currency", "label": _("Local Currency"), "fieldtype": "Link",
		 "options": "Currency", "width": 110},
		{"fieldname": "exchange_rate", "label": _("Exchange Rate"), "fieldtype": "Float",
		 "precision": 6, "width": 120},
		# Which Currency Exchange row the valuation came from. On GDL's data
		# this is routinely months away from the posting date, and the column
		# is what stops that passing unnoticed.
		{"fieldname": "rate_date", "label": _("Rate Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "rate_source", "label": _("Rate Source"), "fieldtype": "Data", "width": 130},
		{"fieldname": "remarks", "label": _("Text"), "fieldtype": "Small Text", "width": 300},
	]
