frappe.listview_settings["Guest Folio"] = {
	add_fields: ["status", "balance"],
	get_indicator(doc) {
		if (doc.status === "Closed") return [__("Closed"), "green", "status,=,Closed"];
		if (Math.abs(flt(doc.balance)) >= 0.005) return [__("Balance Due"), "orange", "status,=,Open"];
		return [__("Open"), "blue", "status,=,Open"];
	},
};
