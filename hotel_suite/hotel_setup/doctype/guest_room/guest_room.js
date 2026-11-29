// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Guest Room", {
	setup(frm) {
		frm.set_query("connecting_room", () => ({ filters: { property: frm.doc.property, name: ["!=", frm.doc.name] } }));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		frm.dashboard.add_indicator(__(frm.doc.housekeeping_status), hotel.STATUS_COLORS[frm.doc.housekeeping_status] || "gray");
		frm.dashboard.add_indicator(__(frm.doc.occupancy_status), hotel.STATUS_COLORS[frm.doc.occupancy_status] || "gray");
		if (frm.doc.service_status !== "In Service") {
			frm.dashboard.add_indicator(__(frm.doc.service_status), "red");
		}
		if (hotel.can("Housekeeping Supervisor", "Front Desk Agent", "Night Auditor")) {
			["Dirty", "Clean", "Inspected"].forEach((status) => {
				if (status !== frm.doc.housekeeping_status) {
					frm.add_custom_button(__(status), () =>
						frappe.xcall("hotel_suite.api.set_room_status", { room: frm.doc.name, status }).then(() => frm.reload_doc()), __("Set Status"));
				}
			});
			frm.add_custom_button(__("Block Room"), () =>
				frappe.new_doc("Room Block", { room: frm.doc.name }), __("Actions"));
		}
		if (frm.doc.current_reservation) {
			frm.add_custom_button(__("Current Stay"), () => frappe.set_route("Form", "Room Reservation", frm.doc.current_reservation), __("View"));
		}
	},
});
