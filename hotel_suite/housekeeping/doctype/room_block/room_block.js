// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Room Block", {
	setup(frm) {
		frm.set_query("room", () => ({ filters: { is_active: 1 } }));
	},
	refresh(frm) {
		if (!frm.is_new() && frm.doc.status === "Active") {
			frm.add_custom_button(__("Return to Service"), () =>
				frappe.prompt({ fieldname: "resolution", fieldtype: "Small Text", label: __("What was done?") }, (v) =>
					frappe.xcall("hotel_suite.api.return_room_to_service", { block: frm.doc.name, resolution: v.resolution }).then(() => frm.reload_doc())
				)
			).addClass("btn-primary");
		}
	},
	from_date(frm) {
		if (frm.doc.from_date && (!frm.doc.to_date || frm.doc.to_date < frm.doc.from_date)) frm.set_value("to_date", frm.doc.from_date);
	},
});
