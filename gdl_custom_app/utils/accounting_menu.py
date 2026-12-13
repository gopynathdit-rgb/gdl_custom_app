"""Put the Ledger Report in the Accounts module's Reports menu.

GDL, 13 Dec 2026: "in the server i need ledger report under account module
report menu". The report's code lives in gdl_custom_app, so its module has to
stay Gdl Custom App - frappe finds a script report by walking the module's
folder, and renaming the module would simply lose the file. What decides
where a report appears in the desk is the workspace link, not the module, so
the link is what this adds.

It goes in the Accounting workspace's Financial Statements card, directly
after General Ledger, which is the report people reach for first and the one
this sits beside in meaning.

Run from after_migrate rather than a patch. The Accounting workspace belongs
to ERPNext, and a migrate that brings a new version of its file re-imports
the record whole, taking any link added to it. A patch would survive until
the next ERPNext upgrade and then quietly stop being true. This runs after
every migrate instead, and does nothing when the link is already there.
"""

import frappe

WORKSPACE = "Accounting"
CARD = "Financial Statements"
AFTER = "General Ledger"
REPORT = "Ledger Report"


def add_ledger_report_link():
	if not frappe.db.exists("Workspace", WORKSPACE) or not frappe.db.exists("Report", REPORT):
		return

	workspace = frappe.get_doc("Workspace", WORKSPACE)
	if any(row.link_to == REPORT and row.type == "Link" for row in workspace.links):
		return

	card, position = _where_it_goes(workspace)
	if card is None:
		return

	row = workspace.append("links", {
		"type": "Link",
		"label": REPORT,
		"link_type": "Report",
		"link_to": REPORT,
		"is_query_report": 1,
		"report_ref_doctype": "GL Entry",
		"dependencies": "GL Entry",
		"onboard": 0,
		"hidden": 0,
	})
	workspace.links.remove(row)
	workspace.links.insert(position, row)
	for i, link in enumerate(workspace.links):
		link.idx = i + 1

	# the card break counts its own children, and the menu is built from that
	# count - leave it alone and the last link of the card drops off the list
	card.link_count = (card.link_count or 0) + 1

	workspace.save(ignore_permissions=True)
	frappe.clear_cache()


def _where_it_goes(workspace):
	"""The card break for CARD, and the index to insert at: just after AFTER,
	or at the end of the card when that report is not there."""
	card = None
	position = None
	for i, link in enumerate(workspace.links):
		if link.type == "Card Break":
			if card is not None:
				break  # the next card has started; stop at the end of ours
			if link.label == CARD:
				card = link
				position = i + 1
			continue
		if card is not None:
			position = i + 1
			if link.link_to == AFTER:
				break
	return card, position
