frappe.listview_settings["Housekeeping Task"] = {
	add_fields: ["status", "priority"],
	get_indicator(doc) {
		return hotel.indicator(doc.status);
	},
	onload(listview) {
		listview.page.add_inner_button(__("Housekeeping Board"), () => frappe.set_route("hotel-housekeeping-board"));
	},
};
