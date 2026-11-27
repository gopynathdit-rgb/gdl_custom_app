"""Electricity billing: bill the demand the tariff works out, not the meter's.

The bill does not always charge the demand the meter recorded:

	case 1  amd == cd              -> amd
	case 2  95% * cd < amd <= cd   -> amd
	case 3  amd < 95% * cd         -> 95% * cd
	case 4  amd > cd               -> amd + (amd - cd)

Cases 1 and 2 are exactly what the demand row already charges. Cases 3 and 4
are not, and the difference goes on a Sales Taxes and Charges row of its own,
so that nothing typed on the item rows is touched.

The demand the meter recorded is the quantity on the demand row - one number,
typed in one place. Actual Max Demand (kVA) is filled from it and shown on the
bill; it is not a second place to type a different figure.
"""

import frappe
from frappe import _
from frappe.utils import flt

CHARGE_FIELD = "gdl_demand_adjustment"
DEMAND_FLOOR = 0.95


def before_validate(doc, method=None):
	"""Runs before ERPNext totals the invoice, so the charge is counted."""
	set_demand_charge(doc)


def set_demand_charge(doc):
	demand = next((row for row in doc.get("items") or [] if "demand" in item_text(row)), None)
	if demand:
		doc.gdl_actual_max_demand = flt(demand.qty)
	amount, description = demand_charge(doc, demand)
	taxes = doc.get("taxes") or []
	kept = [row for row in taxes if not row.get(CHARGE_FIELD)]

	if not amount:
		if len(kept) != len(taxes):
			reindex(doc, kept)
		return

	row = next((r for r in taxes if r.get(CHARGE_FIELD)), None)
	if row is None:
		row = doc.append("taxes", {})
		row.set(CHARGE_FIELD, 1)
	row.charge_type = "Actual"
	row.account_head = income_account(doc, demand)
	row.cost_center = demand.get("cost_center")
	row.description = description
	row.rate = 0
	row.tax_amount = amount
	reindex(doc, kept + [row])


def demand_charge(doc, demand):
	"""What the bill charges on top of the demand row, and what to call it."""
	if not demand:
		return 0.0, ""

	cd = flt(doc.get("gdl_contract_demand"))
	amd = flt(demand.qty)
	if not cd or not amd:
		return 0.0, ""

	if amd > cd:
		billed = amd + (amd - cd)
		description = _("Demand above contract demand")
	elif amd < cd * DEMAND_FLOOR:
		billed = cd * DEMAND_FLOOR
		description = _("Minimum demand, {0}% of contract demand").format(int(DEMAND_FLOOR * 100))
	else:
		return 0.0, ""

	amount = flt((billed - amd) * flt(demand.rate), doc.precision("tax_amount", "taxes"))
	return (amount, description) if amount else (0.0, "")


def income_account(doc, demand):
	return demand.get("income_account") or frappe.get_cached_value(
		"Company", doc.company, "default_income_account"
	)


def reindex(doc, rows):
	for idx, row in enumerate(rows, start=1):
		row.idx = idx
	doc.set("taxes", rows)


def item_text(row):
	return f"{row.get('item_code') or ''} {row.get('item_name') or ''}".lower()
