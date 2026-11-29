// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Housekeeping Task", {
	setup(frm) {
		frm.set_query("charge_code", "minibar", () => ({ filters: { is_active: 1, charge_group: "Minibar" } }));
		frm.set_query("room", () => ({ filters: { is_active: 1 } }));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		const run = (method, args = {}) => frappe.xcall(`hotel_suite.api.${method}`, { task: frm.doc.name, ...args }).then(() => frm.reload_doc());
		if (frm.doc.status === "Pending") {
			frm.add_custom_button(__("Start"), () => run("start_task")).addClass("btn-primary");
		}
		if (["Pending", "In Progress"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Finish"), () => {
				if (frm.is_dirty()) return frappe.msgprint(__("Save the task first."));
				run("finish_task");
			}).addClass(frm.doc.status === "In Progress" ? "btn-primary" : "");
		}
		if (frm.doc.status === "Done" && hotel.can("Housekeeping Supervisor")) {
			frm.add_custom_button(__("Passed Inspection"), () => run("inspect_task", { passed: 1 }), __("Inspect"));
			frm.add_custom_button(__("Failed Inspection"), () =>
				frappe.prompt({ fieldname: "notes", fieldtype: "Small Text", label: __("What needs redoing?"), reqd: 1 }, (v) =>
					run("inspect_task", { passed: 0, notes: v.notes })
				), __("Inspect"));
		}
		frm.add_custom_button(__("Housekeeping Board"), () => frappe.set_route("hotel-housekeeping-board"), __("View"));
	},
});

frappe.ui.form.on("Housekeeping Task Minibar", {
	charge_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		row.charge_code &&
			frappe.db.get_value("Charge Code", row.charge_code, "default_rate").then((r) => {
				frappe.model.set_value(cdt, cdn, "rate", (r.message || {}).default_rate || 0);
			});
	},
	qty(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
	},
	rate(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
	},
});
