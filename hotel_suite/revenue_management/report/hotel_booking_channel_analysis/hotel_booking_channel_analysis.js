// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Hotel Booking Channel Analysis"] = {
	filters: [
		{ fieldname: "property", label: __("Property"), fieldtype: "Link", options: "Hotel Property" },
		{ fieldname: "from_date", label: __("Arrivals From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -30) },
		{ fieldname: "to_date", label: __("Arrivals To"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), 30) },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Booking Channel", "Rate Plan", "Company", "Room Type"], default: "Booking Channel", reqd: 1 },
	],
};
