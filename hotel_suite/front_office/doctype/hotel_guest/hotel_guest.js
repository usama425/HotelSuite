// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Hotel Guest", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.blacklisted) frm.dashboard.set_headline_alert(__("Do not book: {0}", [hotel.escape(frm.doc.blacklist_reason || "")]), "red");
		if (frm.doc.total_stays) {
			frm.dashboard.add_indicator(__("{0} stays · {1} nights", [frm.doc.total_stays, frm.doc.total_nights]), "blue");
		}
		if (!frm.doc.blacklisted) {
			frm.add_custom_button(__("New Reservation"), () =>
				frappe.new_doc("Room Reservation", { guest: frm.doc.name, guest_name: frm.doc.full_name, email: frm.doc.email, phone: frm.doc.phone, company: frm.doc.company })
			);
		}
	},
});
