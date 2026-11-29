// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Lost and Found Item", {
	onload(frm) {
		if (frm.is_new() && !frm.doc.property) {
			frappe.db.get_single_value("HotelSuite Settings", "default_property").then((p) => p && frm.set_value("property", p));
		}
	},
	refresh(frm) {
		if (!frm.is_new() && ["Stored", "Claimed"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Returned to Owner"), () =>
				frappe.prompt({ fieldname: "returned_to", fieldtype: "Data", label: __("Returned To / How"), reqd: 1 }, (v) => {
					frm.set_value({ status: "Returned", returned_to: v.returned_to, returned_on: frappe.datetime.now_datetime() });
					frm.save();
				})
			);
		}
	},
});
