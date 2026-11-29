frappe.listview_settings["Room Reservation"] = {
	add_fields: ["status", "room", "arrival_date", "departure_date", "vip"],
	get_indicator(doc) {
		return hotel.indicator(doc.status);
	},
	onload(listview) {
		listview.page.add_inner_button(__("Room Rack"), () => frappe.set_route("hotel-room-rack"));
		listview.page.add_inner_button(__("Front Desk"), () => frappe.set_route("hotel-front-desk"));
	},
	formatters: {
		guest_name(value, df, doc) {
			return doc.vip ? `${hotel.escape(value)} <span class="indicator-pill yellow">${hotel.escape(doc.vip)}</span>` : hotel.escape(value);
		},
	},
};
