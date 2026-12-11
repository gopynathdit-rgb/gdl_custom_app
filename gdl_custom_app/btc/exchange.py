"""USD -> company-currency (BTN) rate from ERPNext's Currency Exchange master.

Uses the same filters as erpnext.setup.utils.get_exchange_rate (latest entry on
or before the date, optional for_buying / for_selling flag, stale-rate window)
but never calls the external rate API and never returns 0 or a "current" rate:
a missing rate is an error so the user fixes the master data.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

USD = "USD"


def get_usd_rate(posting_date, side=None, company=None):
	"""Return the USD->company currency rate for posting_date.

	side: "for_buying" (receipts/purchases), "for_selling" (sales) or None.
	"""
	company_currency = frappe.get_cached_value(
		"Company", company or frappe.defaults.get_user_default("Company"), "default_currency"
	)
	if company_currency == USD:
		return 1.0

	posting_date = getdate(posting_date)
	filters = [
		["date", "<=", posting_date],
		["from_currency", "=", USD],
		["to_currency", "=", company_currency],
	]
	if side in ("for_buying", "for_selling"):
		filters.append([side, "=", 1])

	settings = frappe.get_cached_doc("Accounts Settings")
	if not settings.get("allow_stale"):
		filters.append(["date", ">", add_days(posting_date, -(settings.get("stale_days") or 0))])

	rows = frappe.get_all(
		"Currency Exchange",
		filters=filters,
		fields=["exchange_rate"],
		order_by="date desc, creation desc",
		limit=1,
	)
	if not rows or not flt(rows[0].exchange_rate):
		frappe.throw(
			_("No {0} to {1} exchange rate found on or before {2}{3}. Add it in Currency Exchange.").format(
				USD, company_currency, posting_date, f" ({side})" if side else ""
			),
			title=_("Missing Exchange Rate"),
		)
	return flt(rows[0].exchange_rate)


def get_nearest_rate(from_currency, to_currency, posting_date, side=None):
	"""The Currency Exchange rate closest to posting_date, before OR after it.

	get_usd_rate above looks only backwards and refuses to guess, which is
	right when a figure is being posted: a rate that does not exist yet must
	not be invented.

	Reporting is the other case. GDL, 11 Dec 2026, on the two-currency ledger:
	"If the transaction was done in BTN, u need to get the exchange rate of
	that date and show there" - and the master holds three rates, all dated
	later than the entries being read. Looking only backwards would leave the
	whole report blank, so the nearest rate either side is used instead, and
	the date it came from is returned with it for the report to show. A rate
	from four months later is a defensible valuation; it is not a same-day
	rate, and nobody reading the column should have to assume which.

	Returns (rate, date_of_rate). (0, None) when the master has nothing at
	all - the caller decides what an empty cell means.
	"""
	if from_currency == to_currency:
		return 1.0, getdate(posting_date)

	posting_date = getdate(posting_date)
	base = [
		["from_currency", "=", from_currency],
		["to_currency", "=", to_currency],
	]
	if side in ("for_buying", "for_selling"):
		base.append([side, "=", 1])

	def one(extra, order):
		rows = frappe.get_all(
			"Currency Exchange", filters=base + [extra],
			fields=["exchange_rate", "date"], order_by=order, limit=1)
		return rows[0] if rows else None

	before = one(["date", "<=", posting_date], "date desc, creation desc")
	after = one(["date", ">", posting_date], "date asc, creation asc")

	if before and after:
		# A tie cannot happen - one is <= and the other is strictly > - but
		# the earlier rate wins a dead heat in distance, being the one that
		# was knowable on the day.
		nearer = before if (posting_date - before.date) <= (after.date - posting_date) else after
	else:
		nearer = before or after

	if not nearer or not flt(nearer.exchange_rate):
		return 0.0, None
	return flt(nearer.exchange_rate), nearer.date
