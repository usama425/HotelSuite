frappe.listview_settings["Guest Room"] = {
	add_fields: ["housekeeping_status", "occupancy_status", "service_status"],
	get_indicator(doc) {
		if (doc.service_status && doc.service_status !== "In Service") {
			return [__(doc.service_status), "red", `service_status,=,${doc.service_status}`];
		}
		return [
			`${__(doc.occupancy_status)} · ${__(doc.housekeeping_status)}`,
			hotel.STATUS_COLORS[doc.housekeeping_status] || "gray",
			`housekeeping_status,=,${doc.housekeeping_status}`,
		];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Housekeeping Board"), () => frappe.set_route("hotel-housekeeping-board"));
	},
};
