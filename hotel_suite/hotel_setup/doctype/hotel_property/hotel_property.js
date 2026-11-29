// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Hotel Property", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.dashboard.add_indicator(__("Business date {0}", [hotel.date(frm.doc.current_business_date)]), "blue");
		frm.add_custom_button(__("Night Audit"), () => frappe.new_doc("Night Audit", { property: frm.doc.name }));
		frm.add_custom_button(__("Room Rack"), () => frappe.set_route("hotel-room-rack"), __("Open"));
		frm.add_custom_button(__("Rooms"), () => frappe.set_route("List", "Guest Room", { property: frm.doc.name }), __("Open"));
	},
});
