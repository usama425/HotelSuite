// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Guest Folio", {
	setup(frm) {
		frm.set_query("company", () => ({ filters: { is_active: 1 } }));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		const reload = () => frm.reload_doc();
		frm.dashboard.add_indicator(__("Balance {0}", [hotel.money(frm.doc.balance)]), Math.abs(flt(frm.doc.balance)) < 0.005 ? "green" : "orange");
		if (frm.doc.invoice_no) frm.dashboard.add_indicator(__("Invoice {0}", [frm.doc.invoice_no]), "blue");
		const can_write = frm.perm[0] && frm.perm[0].write;
		if (!can_write) return;
		if (frm.doc.status === "Open") {
			frm.add_custom_button(__("Post Charge"), () => hotel.post_charge_dialog(frm.doc.name, reload)).addClass("btn-primary");
			frm.add_custom_button(__("Take Payment"), () => hotel.payment_dialog(frm.doc.name, flt(frm.doc.balance), reload));
			frm.add_custom_button(__("Transfer Lines"), () => frm.trigger("transfer"), __("Lines"));
			frm.add_custom_button(__("Split a Charge"), () => frm.trigger("split"), __("Lines"));
			frm.add_custom_button(__("Void a Line"), () => frm.trigger("void"), __("Lines"));
			if (hotel.can("Night Auditor")) {
				frm.add_custom_button(__("Post a Correction"), () => frm.trigger("correction"), __("Lines"));
			}
			if (Math.abs(flt(frm.doc.balance)) < 0.005) {
				frm.add_custom_button(__("Close Folio"), () =>
					frappe.confirm(__("Close this folio and give it an invoice number?"), () =>
						frappe.xcall("hotel_suite.api.close_folio", { folio: frm.doc.name }).then(reload)
					)
				);
			}
		} else if (hotel.can()) {
			frm.add_custom_button(__("Reopen"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Data", label: __("Reason"), reqd: 1 }, (v) =>
					frappe.xcall("hotel_suite.api.reopen_folio", { folio: frm.doc.name, reason: v.reason }).then(reload)
				)
			);
		}
		frm.add_custom_button(__("Reservation"), () => frappe.set_route("Form", "Room Reservation", frm.doc.reservation), __("View"));
	},

	line_options(frm, filter) {
		return (frm.doc.transactions || [])
			.filter((row) => !row.is_void && (!filter || filter(row)))
			.map((row) => ({
				value: row.name,
				label: `${hotel.date(row.posting_date)} · ${row.description || row.charge_code || row.payment_method} · ${hotel.money(row.amount)}${row.entry_type === "Payment" ? " (" + __("payment") + ")" : ""}`,
			}));
	},

	void(frm) {
		const options = frm.events.line_options(frm);
		if (!options.length) return frappe.msgprint(__("Nothing to void."));
		const d = new frappe.ui.Dialog({
			title: __("Void a Line"),
			fields: [
				{ fieldname: "row", fieldtype: "Select", label: __("Line"), options, reqd: 1 },
				{ fieldname: "reason", fieldtype: "Data", label: __("Reason"), reqd: 1 },
				{ fieldname: "note", fieldtype: "HTML", options: `<p class="text-muted small">${__("Only lines of today's business day can be voided. Older lines need a correction.")}</p>` },
			],
			primary_action_label: __("Void"),
			primary_action(values) {
				frappe.xcall("hotel_suite.api.void_transaction", { folio: frm.doc.name, row: values.row, reason: values.reason }).then(() => {
					d.hide();
					frm.reload_doc();
				});
			},
		});
		d.show();
	},

	correction(frm) {
		const options = frm.events.line_options(frm, (r) => r.entry_type === "Charge" && flt(r.amount) > 0);
		if (!options.length) return frappe.msgprint(__("There are no charges to correct."));
		const d = new frappe.ui.Dialog({
			title: __("Post a Correction"),
			fields: [
				{ fieldname: "row", fieldtype: "Select", label: __("Charge"), options, reqd: 1 },
				{ fieldname: "amount", fieldtype: "Currency", label: __("Amount to Take Off"), reqd: 1 },
				{ fieldname: "reason", fieldtype: "Data", label: __("Reason"), reqd: 1 },
			],
			primary_action_label: __("Post Correction"),
			primary_action(values) {
				frappe.xcall("hotel_suite.api.post_correction", { folio: frm.doc.name, ...values }).then(() => {
					d.hide();
					frm.reload_doc();
				});
			},
		});
		d.show();
	},

	pick_target(frm, title, callback, optional) {
		frappe.xcall("hotel_suite.api.target_folios", { folio: frm.doc.name }).then((targets) => {
			if (!targets.length && !optional) {
				frappe.msgprint(__("There is no other open folio. Create one from the reservation first."));
				return;
			}
			callback(
				targets.map((t) => ({
					value: t.name,
					label: `${t.room_number || "-"} · ${t.guest_name} · ${__("Folio {0}", [t.folio_window])} · ${t.bill_to_name || ""}`,
				}))
			);
		});
	},

	transfer(frm) {
		const lines = frm.events.line_options(frm);
		if (!lines.length) return frappe.msgprint(__("Nothing to transfer."));
		frm.events.pick_target(frm, __("Transfer"), (targets) => {
			const d = new frappe.ui.Dialog({
				title: __("Transfer Lines"),
				fields: [
					{ fieldname: "target", fieldtype: "Select", label: __("To Folio"), options: targets, reqd: 1 },
					{ fieldname: "rows", fieldtype: "MultiCheck", label: __("Lines"), options: lines, columns: 1, reqd: 1 },
				],
				primary_action_label: __("Transfer"),
				primary_action(values) {
					if (!(values.rows || []).length) return frappe.msgprint(__("Tick the lines to transfer."));
					frappe
						.xcall("hotel_suite.api.transfer_transactions", { folio: frm.doc.name, rows: values.rows, target_folio: values.target })
						.then((r) => {
							d.hide();
							frappe.show_alert({ message: __("{0} lines transferred", [r.moved]), indicator: "green" });
							frm.reload_doc();
						});
				},
			});
			d.show();
		});
	},

	split(frm) {
		const lines = frm.events.line_options(frm, (r) => r.entry_type === "Charge");
		if (!lines.length) return frappe.msgprint(__("There are no charges to split."));
		frm.events.pick_target(
			frm,
			__("Split"),
			(targets) => {
				const d = new frappe.ui.Dialog({
					title: __("Split a Charge"),
					fields: [
						{ fieldname: "row", fieldtype: "Select", label: __("Charge"), options: lines, reqd: 1 },
						{ fieldname: "mode", fieldtype: "Select", label: __("Split By"), options: ["Percent", "Amount"], default: "Percent" },
						{ fieldname: "value", fieldtype: "Float", label: __("Part to Move"), default: 50, reqd: 1 },
						{ fieldname: "target", fieldtype: "Select", label: __("Move It To"), options: [{ value: "", label: __("This folio (two lines)") }, ...targets] },
					],
					primary_action_label: __("Split"),
					primary_action(values) {
						frappe
							.xcall("hotel_suite.api.split_transaction", {
								folio: frm.doc.name,
								row: values.row,
								mode: values.mode,
								value: values.value,
								target_folio: values.target || null,
							})
							.then(() => {
								d.hide();
								frm.reload_doc();
							});
					},
				});
				d.show();
			},
			true
		);
	},
});
