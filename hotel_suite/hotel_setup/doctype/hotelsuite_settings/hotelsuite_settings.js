// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("HotelSuite Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Load Sample Data"), () => {
			frappe.confirm(
				__("Create 30 rooms, rates, guests and three days of bookings, stays and night audits in the default property? This only works in a hotel with no rooms or bookings yet."),
				() =>
					frappe.xcall("hotel_suite.api.load_sample_data").then((r) => {
						frappe.msgprint(__("Sample hotel ready: {0} rooms, {1} bookings, {2} night audits.", [r.rooms, r.reservations, r.night_audits]));
						frappe.set_route("hotel-room-rack");
					}),
			);
		});
		frm.add_custom_button(__("Room Rack"), () => frappe.set_route("hotel-room-rack"), __("Open"));
		frm.add_custom_button(__("Booking Page"), () => window.open("/book-a-room"), __("Open"));
	},
});
