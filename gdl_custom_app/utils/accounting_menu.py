"""Put the Ledger Report in the Accounts module's Reports menu.

GDL, 13 Dec 2026: "in the server i need ledger report under account module
report menu". The report's code lives in gdl_custom_app, so its module has to
stay Gdl Custom App - frappe finds a script report by walking the module's
folder, and renaming the module would simply lose the file. What decides
where a report appears in the desk is the menu record, not the module.

There are two such records in v16, and a report has to be in both to be where
people look for it:

  * the Accounting WORKSPACE - the Financial Statements card on the page body
  * the Accounts SIDEBAR - the collapsible Reports group down the left

They are separate doctypes with separate rows, which is easy to miss: adding
the workspace link alone puts the report on the page while the sidebar menu
still has no sign of it. Both go in directly after General Ledger, the report
people reach for first and the one this reads beside.

Run from after_migrate rather than a patch. Both records belong to ERPNext,
and a migrate carrying a new version of either file re-imports it whole,
taking anything added to it. A patch would hold until the next ERPNext
upgrade and then quietly stop being true. This re-asserts both after every
migrate and does nothing once they are there.
"""

import frappe
from frappe.desk.doctype.sidebar.sidebar import SYSTEM_WRITE_FLAGS

WORKSPACE = "Accounting"
CARD = "Financial Statements"
SIDEBAR = "Accounts"
GROUP = "Reports"
AFTER = "General Ledger"
REPORT = "Ledger Report"


def add_ledger_report_link():
	if not frappe.db.exists("Report", REPORT):
		return
	_into_the_workspace_card()
	_into_the_sidebar()
	frappe.clear_cache()


def _into_the_workspace_card():
	if not frappe.db.exists("Workspace", WORKSPACE):
		return

	workspace = frappe.get_doc("Workspace", WORKSPACE)
	if _already_there(workspace.links):
		return

	card, position = _slot(workspace.links, "Card Break", CARD)
	if card is None:
		return

	_put(workspace, "links", position, {
		"type": "Link",
		"label": REPORT,
		"link_type": "Report",
		"link_to": REPORT,
		"is_query_report": 1,
		"report_ref_doctype": "GL Entry",
		"onboard": 0,
		"hidden": 0,
	})
	# the card break counts its own children, and the card is built from that
	# count - leave it alone and the last report of the card drops off
	card.link_count = (card.link_count or 0) + 1
	workspace.save(ignore_permissions=True)


def _into_the_sidebar():
	if not frappe.db.exists("Sidebar", SIDEBAR):
		return

	sidebar = frappe.get_doc("Sidebar", SIDEBAR)
	if _already_there(sidebar.items):
		return
	if not _may_write(sidebar):
		# Called outside a migrate on a site that is not in developer mode.
		# Frappe refuses to let an app's own sidebar be edited there, and it
		# is right to: the page link is already in, and throwing here would
		# take a migrate down over a menu entry.
		return

	group, position = _slot(sidebar.items, "Section Break", GROUP)
	if group is None:
		return

	# `child` is what indents the row under the group; without it the report
	# sits outside the Reports menu as a heading of its own
	_put(sidebar, "items", position, {
		"type": "Link",
		"label": REPORT,
		"link_type": "Report",
		"link_to": REPORT,
		"collapsible": 1,
		"child": 1,
		"hidden": 0,
	})
	sidebar.save(ignore_permissions=True)


def _may_write(sidebar):
	"""Whether frappe will accept a write to this sidebar.

	A standard sidebar belongs to its app, and v16 refuses to edit one unless
	the site is in developer mode or the write is part of a system operation -
	a migrate, an install, a patch. after_migrate runs inside the migrate's
	own window, with in_migrate still set, so the hook qualifies; the same
	call from a console on a customer site does not. The flag tuple is
	imported rather than copied so the two cannot drift apart.
	"""
	if not sidebar.get("standard"):
		return True
	if frappe.conf.get("developer_mode"):
		return True
	return any(frappe.flags.get(flag) for flag in SYSTEM_WRITE_FLAGS)


def _already_there(rows):
	return any(row.link_to == REPORT and row.type == "Link" for row in rows)


def _slot(rows, break_type, label):
	"""The group row, and the index to insert at: just after AFTER, or at the
	end of the group when that report is not in it."""
	group = None
	position = None
	for i, row in enumerate(rows):
		if row.type == break_type:
			if group is not None:
				break  # the next group has started; stop at the end of ours
			if row.label == label:
				group = row
				position = i + 1
			continue
		if group is not None:
			position = i + 1
			if row.link_to == AFTER:
				break
	return group, position


def _put(doc, table, position, values):
	row = doc.append(table, values)
	doc.get(table).remove(row)
	doc.get(table).insert(position, row)
	for i, each in enumerate(doc.get(table)):
		each.idx = i + 1
