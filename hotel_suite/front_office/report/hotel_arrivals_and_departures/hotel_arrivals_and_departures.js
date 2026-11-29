// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Hotel Arrivals and Departures"] = {
	filters: [
		{ fieldname: "property", label: __("Property"), fieldtype: "Link", options: "Hotel Property" },
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", description: __("Empty = the business date") },
		{ fieldname: "show", label: __("Show"), fieldtype: "Select", options: ["Arrivals", "Departures", "In House"], default: "Arrivals", reqd: 1 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "status" && data) value = hotel.pill(data.status);
		if (column.fieldname === "balance" && data && Math.abs(data.balance) >= 0.005) value = `<b>${value}</b>`;
		return value;
	},
};
