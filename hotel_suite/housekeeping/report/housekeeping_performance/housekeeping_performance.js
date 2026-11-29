// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Housekeeping Performance"] = {
	filters: [
		{ fieldname: "property", label: __("Property"), fieldtype: "Link", options: "Hotel Property" },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -6) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "attendant", label: __("Attendant"), fieldtype: "Link", options: "Housekeeping Attendant" },
	],
};
