// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Hotel Guest Ledger"] = {
	filters: [
		{ fieldname: "property", label: __("Property"), fieldtype: "Link", options: "Hotel Property" },
		{ fieldname: "include_settled", label: __("Include Settled Folios"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "stay_status" && data) value = hotel.pill(data.stay_status);
		if (column.fieldname === "balance" && data && data.stay_status !== "Checked In" && Math.abs(data.balance) >= 0.005) {
			value = `<span class="text-danger"><b>${value}</b></span>`;
		}
		return value;
	},
};
