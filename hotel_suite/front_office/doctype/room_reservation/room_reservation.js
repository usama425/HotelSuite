// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Room Reservation", {
	setup(frm) {
		frm.set_query("room", () => ({
			filters: { property: frm.doc.property, is_active: 1 },
		}));
		frm.set_query("rate_plan", () => ({ filters: { is_active: 1 } }));
		frm.set_query("charge_code", "extras", () => ({ filters: { is_active: 1, charge_group: ["not in", ["Room", "City Tax"]] } }));
		frm.set_query("company", () => ({ filters: { is_active: 1 } }));
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.property) {
			frappe.db.get_single_value("HotelSuite Settings", "default_property").then((p) => p && frm.set_value("property", p));
		}
	},

	refresh(frm) {
		frm.trigger("load_business_date").then(() => {
			frm.trigger("add_buttons");
			frm.trigger("show_quote");
		});
		frm.trigger("show_folios");
		if (frm.doc.guest_preferences) {
			frm.dashboard.set_headline_alert(
				`<b>${__("Guest preferences")}:</b> ${hotel.escape(frm.doc.guest_preferences)}`,
				"blue"
			);
		}
	},

	load_business_date(frm) {
		if (!frm.doc.property) return Promise.resolve();
		return frappe.db.get_value("Hotel Property", frm.doc.property, "current_business_date").then((r) => {
			frm.business_date = (r.message || {}).current_business_date;
		});
	},

	add_buttons(frm) {
		if (frm.is_new()) return;
		const doc = frm.doc;
		const stay = { ...doc };
		const reload = () => frm.reload_doc();
		const today = frm.business_date;
		const can_write = frm.perm[0] && frm.perm[0].write;
		if (!can_write) return;
		if (["Tentative", "Confirmed"].includes(doc.status)) {
			if (doc.arrival_date === today) {
				frm.add_custom_button(__("Check In"), () => hotel.check_in_dialog(stay, reload)).addClass("btn-primary");
			}
			if (doc.status === "Tentative") {
				frm.add_custom_button(__("Confirm"), () =>
					frappe.xcall("hotel_suite.api.confirm_reservation", { reservation: doc.name }).then(reload)
				);
			}
			frm.add_custom_button(__("Assign Room"), () => hotel.assign_room_dialog(stay, reload), __("Actions"));
			if (doc.status === "Confirmed" && today && doc.arrival_date <= today) {
				frm.add_custom_button(__("No-Show"), () => hotel.no_show(stay, reload), __("Actions"));
			}
			frm.add_custom_button(__("Cancel Booking"), () => hotel.cancel_dialog(stay, reload), __("Actions"));
		}
		if (doc.status === "Checked In") {
			frm.add_custom_button(__("Check Out"), () => hotel.check_out(stay, reload)).addClass("btn-primary");
			frm.add_custom_button(__("Move Room"), () => hotel.move_room_dialog(stay, reload), __("Actions"));
			frm.add_custom_button(__("Post Charge"), () => frm.trigger("post_to_folio"), __("Actions"));
			frm.add_custom_button(__("Take Payment"), () => frm.trigger("pay_folio"), __("Actions"));
		}
		if (["Tentative", "Confirmed", "Checked In"].includes(doc.status)) {
			frm.add_custom_button(__("Take Deposit / Payment"), () => frm.trigger("pay_folio"), __("Folios"));
			frm.add_custom_button(__("New Folio"), () => frm.trigger("new_folio"), __("Folios"));
		}
		frm.add_custom_button(__("Folios"), () => frappe.set_route("List", "Guest Folio", { reservation: doc.name }), __("Folios"));
		frm.add_custom_button(__("Room Rack"), () => frappe.set_route("hotel-room-rack", { start: doc.arrival_date }), __("View"));
		if (doc.status === "Checked In" || doc.arrival_date === today) {
			frm.add_custom_button(
				__("Registration Card"),
				() =>
					window.open(
						frappe.urllib.get_full_url(
							`/printview?doctype=${encodeURIComponent(doc.doctype)}&name=${encodeURIComponent(doc.name)}&format=${encodeURIComponent("HotelSuite Registration Card")}&trigger_print=1`
						)
					),
				__("View")
			);
		}
	},

	pick_folio(frm, callback) {
		frappe.xcall("hotel_suite.api.reservation_folios", { reservation: frm.doc.name }).then((folios) => {
			const open = folios.filter((f) => f.status === "Open");
			if (!open.length) {
				frappe.msgprint(__("There is no open folio."));
				return;
			}
			if (open.length === 1) return callback(open[0]);
			const d = new frappe.ui.Dialog({
				title: __("Which Folio?"),
				fields: [
					{
						fieldname: "folio",
						fieldtype: "Select",
						label: __("Folio"),
						reqd: 1,
						options: open.map((f) => ({ value: f.name, label: `${f.folio_window} · ${f.bill_to_name || ""} · ${hotel.money(f.balance)}` })),
					},
				],
				primary_action_label: __("Continue"),
				primary_action(values) {
					d.hide();
					callback(open.find((f) => f.name === values.folio));
				},
			});
			d.show();
		});
	},

	post_to_folio(frm) {
		frm.events.pick_folio(frm, (folio) => hotel.post_charge_dialog(folio.name, () => frm.trigger("show_folios")));
	},

	pay_folio(frm) {
		frm.events.pick_folio(frm, (folio) =>
			hotel.payment_dialog(folio.name, flt(folio.balance), () => frm.reload_doc())
		);
	},

	new_folio(frm) {
		const d = new frappe.ui.Dialog({
			title: __("New Folio"),
			fields: [
				{ fieldname: "bill_to", fieldtype: "Select", label: __("Bill To"), options: ["Guest", "Company"], default: "Guest" },
				{ fieldname: "company", fieldtype: "Link", options: "Hotel Company", label: __("Company"), depends_on: "eval:doc.bill_to=='Company'", default: frm.doc.company },
			],
			primary_action_label: __("Create"),
			primary_action(values) {
				frappe.xcall("hotel_suite.api.new_folio", { reservation: frm.doc.name, ...values }).then((name) => {
					d.hide();
					frappe.set_route("Form", "Guest Folio", name);
				});
			},
		});
		d.show();
	},

	show_folios(frm) {
		if (frm.is_new()) return;
		frappe.xcall("hotel_suite.api.reservation_folios", { reservation: frm.doc.name }).then((folios) => {
			const open = folios.filter((f) => f.status === "Open");
			const balance = open.reduce((sum, f) => sum + flt(f.balance), 0);
			if (folios.length) {
				frm.dashboard.add_indicator(__("Balance due {0}", [hotel.money(balance)]), Math.abs(balance) < 0.005 ? "green" : "orange");
			}
			if (flt(frm.doc.deposit_required) > flt(frm.doc.deposit_paid) + 0.005 && ["Tentative", "Confirmed"].includes(frm.doc.status)) {
				frm.dashboard.add_indicator(
					__("Deposit {0} of {1} paid", [hotel.money(frm.doc.deposit_paid), hotel.money(frm.doc.deposit_required)]),
					"red"
				);
			}
		});
	},

	show_quote(frm) {
		const d = frm.doc;
		const wrapper = frm.fields_dict.rate_plan && frm.get_field("rate_plan").$wrapper;
		if (!wrapper) return;
		wrapper.find(".hs-quote").remove();
		if (!["Tentative", "Confirmed"].includes(d.status) || !(d.rate_plan && d.room_type && d.arrival_date && d.departure_date)) return;
		if (d.departure_date <= d.arrival_date) return;
		frappe
			.xcall("hotel_suite.api.quote", {
				rate_plan: d.rate_plan,
				room_type: d.room_type,
				arrival_date: d.arrival_date,
				departure_date: d.departure_date,
				adults: d.adults || 1,
				children: d.children || 0,
				manual_rate: d.manual_rate ? d.nightly_rate : null,
				company: d.company,
			})
			.then((q) => {
				const problems = (q.problems || []).map((p) => `<div class="text-danger">${p}</div>`).join("");
				const html = `<div class="hs-quote">
					<div><b>${__("Quote")}:</b> ${q.count} ${__("nights")} · ${__("room")} ${hotel.money(q.room_total)}
					${q.package_total ? ` + ${__("packages")} ${hotel.money(q.package_total)}` : ""} = <b>${hotel.money(q.total)}</b></div>
					<div class="text-muted small">${hotel.escape(q.policy || "")}</div>${problems}</div>`;
				wrapper.find(".hs-quote").remove();
				wrapper.append(html);
			});
		if (d.property && frm.is_new()) {
			frappe
				.xcall("hotel_suite.api.room_type_availability", {
					property: d.property,
					arrival_date: d.arrival_date,
					departure_date: d.departure_date,
					reservation: d.name,
				})
				.then((rows) => {
					const row = rows.find((r) => r.room_type === d.room_type);
					if (row) {
						frm.set_df_property(
							"room_type",
							"description",
							row.free > 0 ? __("{0} of {1} rooms free on every night", [row.free, row.rooms]) : `<span class="text-danger">${__("Fully booked on at least one night")}</span>`
						);
					}
				});
		}
	},

	arrival_date(frm) {
		if (frm.doc.arrival_date && (!frm.doc.departure_date || frm.doc.departure_date <= frm.doc.arrival_date)) {
			frm.set_value("departure_date", frappe.datetime.add_days(frm.doc.arrival_date, 1));
		}
		frm.trigger("show_quote");
	},
	departure_date: (frm) => frm.trigger("show_quote"),
	room_type: (frm) => frm.trigger("show_quote"),
	rate_plan: (frm) => frm.trigger("show_quote"),
	adults: (frm) => frm.trigger("show_quote"),
	children: (frm) => frm.trigger("show_quote"),
	manual_rate: (frm) => frm.trigger("show_quote"),
	nightly_rate: (frm) => frm.trigger("show_quote"),

	guest(frm) {
		if (!frm.doc.guest) return;
		frappe.db.get_value("Hotel Guest", frm.doc.guest, ["full_name", "email", "phone", "company"]).then((r) => {
			const g = r.message || {};
			frm.set_value("guest_name", g.full_name);
			if (!frm.doc.email) frm.set_value("email", g.email);
			if (!frm.doc.phone) frm.set_value("phone", g.phone);
			if (!frm.doc.company && g.company) frm.set_value("company", g.company);
		});
	},

	company(frm) {
		if (frm.doc.company && frm.is_new()) {
			frappe.db.get_value("Hotel Company", frm.doc.company, "rate_plan").then((r) => {
				const plan = (r.message || {}).rate_plan;
				if (plan) frm.set_value("rate_plan", plan);
			});
		}
	},
});

frappe.ui.form.on("Reservation Extra", {
	charge_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.charge_code) return;
		frappe.db.get_value("Charge Code", row.charge_code, "default_rate").then((r) => {
			frappe.model.set_value(cdt, cdn, "rate", (r.message || {}).default_rate || 0);
		});
	},
});
