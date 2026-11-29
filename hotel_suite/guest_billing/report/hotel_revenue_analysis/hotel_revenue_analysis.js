// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Hotel Revenue Analysis"] = {
	filters: [
		{ fieldname: "property", label: __("Property"), fieldtype: "Link", options: "Hotel Property" },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -30) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Charge Group", "Charge", "Business Day"], default: "Charge Group", reqd: 1 },
	],
};
