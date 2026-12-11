// Copyright (c) 2026, GDL and contributors
frappe.query_reports["Ledger Report"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.defaults.get_user_default("year_start_date"),
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.defaults.get_user_default("year_end_date"),
		},
		{
			fieldname: "account",
			label: __("GL Account"),
			fieldtype: "Link",
			options: "Account",
			get_query: function () {
				return { filters: { company: frappe.query_report.get_filter_value("company") } };
			},
		},
		{
			fieldname: "cost_center",
			label: __("Cost Center"),
			fieldtype: "Link",
			options: "Cost Center",
		},
		{
			fieldname: "second_currency",
			label: __("Second Currency"),
			fieldtype: "Link",
			options: "Currency",
			reqd: 1,
			default: "USD",
		},
		{
			// GDL has both a buying and a selling rate on the same date, and
			// they differ by about 3%. Left blank, whichever was entered last
			// for the date is used; pick a side to be certain which.
			fieldname: "rate_basis",
			label: __("Rate Basis"),
			fieldtype: "Select",
			options: ["", __("Buying"), __("Selling")].join("\n"),
		},
	],
};
