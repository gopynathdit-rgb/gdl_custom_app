# Copyright (c) 2026, GDL and contributors
"""Trial balance with one column per cost centre.

One row per GL account. The Total column is the account's net movement for the
period; the cost centre columns split that same total across the cost centres
the entries were posted to. Entries posted without a cost centre land in their
own column, so the cost centre columns always add back up to the total.

The shape follows the spreadsheet GDL sent: the account's code rather than its
full name, its description beside it, and a cell left empty where a cost centre
has nothing in it, so the figures that are there stand out among the eight or
so columns that usually are not.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

NO_COST_CENTER = "no_cost_center"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate(filters)
	entries = get_entries(filters)
	centers = centers_in_play(entries)
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	return get_columns(centers), build_rows(entries, centers, currency)


def validate(filters):
	for field, label in (("company", _("Company")), ("from_date", _("From Date")), ("to_date", _("To Date"))):
		if not filters.get(field):
			frappe.throw(_("{0} is required").format(label))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date"))


def get_entries(filters):
	where = {
		"company": filters.company,
		"is_cancelled": 0,
		"posting_date": ["between", [filters.from_date, filters.to_date]],
	}
	if filters.cost_center:
		where["cost_center"] = ["in", cost_center_and_children(filters.cost_center)]
	if filters.account:
		where["account"] = filters.account

	# Depreciation is posted once per finance book, so counting every book together
	# would count it twice. ERPNext's own Trial Balance leaves book entries out until
	# a book is named, and then shows that book alongside the unbooked entries.
	or_filters = None
	if filters.finance_book:
		or_filters = [["finance_book", "=", filters.finance_book], ["finance_book", "is", "not set"]]
	else:
		where["finance_book"] = ["is", "not set"]

	return frappe.get_all(
		"GL Entry",
		filters=where,
		or_filters=or_filters,
		fields=["account", "cost_center", "debit", "credit"],
		order_by="account",
		limit_page_length=0,
	)


def cost_center_and_children(cost_center):
	"""A group cost centre stands for everything beneath it, as it does elsewhere in ERPNext."""
	lft, rgt = frappe.get_cached_value("Cost Center", cost_center, ["lft", "rgt"])
	return [
		row.name
		for row in frappe.get_all("Cost Center", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, fields=["name"])
	]


def centers_in_play(entries):
	"""The cost centres this period actually used, in account-code order, blanks last."""
	names = sorted({entry.cost_center for entry in entries if entry.cost_center})
	coded = (
		{
			row.name: row
			for row in frappe.get_all(
				"Cost Center",
				filters={"name": ["in", names]},
				fields=["name", "cost_center_number", "cost_center_name"],
			)
		}
		if names
		else {}
	)
	centers = [
		frappe._dict(key=key_for(name), name=name, label=center_label(coded.get(name), name))
		for name in names
	]
	if any(not entry.cost_center for entry in entries):
		centers.append(frappe._dict(key=NO_COST_CENTER, name=None, label=_("No Cost Center")))
	return centers


def center_label(cost_center, fallback):
	"""Head each column with the cost centre's own name.

	GDL, 15 Dec 2026: "Can u give the actual cost Center name. Instead of
	Cost Center (BGD) like this." The spreadsheet headed its columns with
	codes because that is what it was exported from; here the name is to
	hand, and it is what people reading the report know the place by.

	The docname is the fallback, never a blank: a column nobody can name is
	a column nobody can use."""
	if not cost_center:
		return fallback
	return cost_center.cost_center_name or fallback


def key_for(cost_center):
	return "cc_" + frappe.scrub(cost_center) if cost_center else NO_COST_CENTER


def build_rows(entries, centers, currency):
	rows = {}
	for entry in entries:
		row = rows.setdefault(entry.account, blank_row(entry.account, centers, currency))
		amount = flt(entry.debit) - flt(entry.credit)
		row[key_for(entry.cost_center)] = flt(row[key_for(entry.cost_center)] + amount)
		row["total"] = flt(row["total"] + amount)

	described = account_details(rows)
	data = []
	for account in sorted(rows):
		row = rows[account]
		if not carries_anything(row, centers):
			continue
		detail = described.get(account) or frappe._dict()
		row["account"] = detail.get("account_number") or account
		row["account_name"] = detail.get("account_name") or ""
		empty_the_untouched_cells(row, centers)
		data.append(row)
	return data


def empty_the_untouched_cells(row, centers):
	"""A cost centre with nothing in it is left blank rather than set to nil.

	Most accounts touch one or two of the cost centres, so a grid of zeroes
	would bury the few figures that are actually there. The Total is always
	printed, nil included: an account that nets off across cost centres is
	saying something, and GDL's sheet prints that 0.00 too."""
	for center in centers:
		if not flt(row[center.key]):
			row[center.key] = None


def blank_row(account, centers, currency):
	row = frappe._dict(account=account, account_name="", currency=currency, total=0.0)
	for center in centers:
		row[center.key] = 0.0
	return row


def carries_anything(row, centers):
	"""An account whose every cell is zero says nothing; one that nets to zero across
	cost centres still does, so test the cells and not just the total."""
	return bool(flt(row["total"]) or any(flt(row[center.key]) for center in centers))


def account_details(rows):
	"""The code and description behind each account's full name.

	An account that was never given a number keeps its full name in the code
	column; the column is what the account is known by, and a blank is not."""
	if not rows:
		return {}
	return {
		row.name: row
		for row in frappe.get_all(
			"Account",
			filters={"name": ["in", list(rows)]},
			fields=["name", "account_number", "account_name"],
		)
	}


def get_columns(centers):
	columns = [
		{
			"fieldname": "account",
			"label": _("GL Account"),
			"fieldtype": "Data",
			"width": 140,
		},
		{
			"fieldname": "account_name",
			"label": _("GL Account Description"),
			"fieldtype": "Data",
			"width": 280,
		},
		{
			"fieldname": "total",
			"label": _("Total"),
			"fieldtype": "Currency",
			"options": "currency",
			"width": 140,
		},
	]
	for center in centers:
		columns.append(
			{
				"fieldname": center.key,
				"label": center.label,
				"fieldtype": "Currency",
				"options": "currency",
				"width": 160,
			}
		)
	return columns
