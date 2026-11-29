// Shared desk helpers for HotelSuite (loaded on every desk page through app_include_js): status colours and the
// front desk dialogs (check-in, check-out, cancel, move room, post charge, take payment) used by the reservation
// and folio forms, the Front Desk page and the Room Rack.
frappe.provide("hotel");

hotel.STATUS_COLORS = {
	Tentative: "orange",
	Confirmed: "blue",
	"Checked In": "green",
	"Checked Out": "gray",
	Cancelled: "red",
	"No Show": "purple",
	Open: "orange",
	Closed: "green",
	Pending: "orange",
	"In Progress": "yellow",
	Done: "blue",
	Inspected: "green",
	Dirty: "red",
	Cleaning: "yellow",
	Clean: "blue",
	Vacant: "green",
	Occupied: "blue",
	"In Service": "green",
	"Out of Order": "red",
	"Out of Service": "gray",
	Active: "red",
	Completed: "green",
	Stored: "orange",
	Claimed: "blue",
	Returned: "green",
	Disposed: "gray",
};

hotel.indicator = function (status, field = "status") {
	return [__(status), hotel.STATUS_COLORS[status] || "gray", `${field},=,${status}`];
};

hotel.pill = function (text) {
	const color = hotel.STATUS_COLORS[text] || "gray";
	return `<span class="indicator-pill ${color}">${hotel.escape(__(text || ""))}</span>`;
};

hotel.escape = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
hotel.money = (value) => format_currency(value || 0);
hotel.date = (value) => (value ? frappe.datetime.str_to_user(value) : "");
hotel.can = (...roles) => frappe.user.has_role(["System Manager", "Hotel Manager", ...roles]);

// ---------------------------------------------------------------- room picker
hotel.room_options = function (stay, any_type) {
	return frappe.xcall("hotel_suite.api.free_rooms", {
		property: stay.property,
		arrival_date: stay.arrival_date,
		departure_date: stay.departure_date,
		room_type: any_type ? null : stay.room_type,
		reservation: stay.name,
	});
};

hotel.room_label = function (room) {
	const state = room.ready ? __("ready") : __(room.housekeeping_status || "").toLowerCase();
	const extra = room.service_status !== "In Service" ? ` · ${__(room.service_status)}` : "";
	return `${room.room_number} · ${room.room_type} · ${__("floor {0}", [room.floor || 0])} · ${state}${extra}`;
};

hotel.assign_room_dialog = function (stay, after) {
	hotel.room_options(stay, true).then((rooms) => {
		if (!rooms.length) {
			frappe.msgprint(__("No room is free for these dates."));
			return;
		}
		const options = rooms.map((r) => ({ value: r.name, label: hotel.room_label(r) }));
		const d = new frappe.ui.Dialog({
			title: __("Assign a Room"),
			fields: [
				{ fieldname: "room", fieldtype: "Select", label: __("Room"), options, reqd: 1, default: options[0].value },
				{
					fieldname: "reason",
					fieldtype: "Data",
					label: __("Reason (for a different room type)"),
					depends_on: `eval:${JSON.stringify(rooms.filter((r) => r.room_type !== stay.room_type).map((r) => r.name))}.includes(doc.room)`,
				},
			],
			primary_action_label: __("Assign"),
			primary_action(values) {
				frappe
					.xcall("hotel_suite.api.assign_room", { reservation: stay.name, room: values.room, reason: values.reason })
					.then(() => {
						d.hide();
						frappe.show_alert({ message: __("Room assigned"), indicator: "green" });
						after && after();
					});
			},
		});
		d.show();
	});
};

// ---------------------------------------------------------------- check-in
hotel.check_in_dialog = function (stay, after) {
	Promise.all([
		hotel.room_options(stay, true),
		frappe.db.get_value("Hotel Guest", stay.guest, ["id_type", "id_number", "nationality"]),
	]).then(([rooms, guest]) => {
		const g = (guest && guest.message) || {};
		const ready = rooms.filter((r) => r.ready || r.name === stay.room);
		const options = ready.map((r) => ({ value: r.name, label: hotel.room_label(r) }));
		if (!options.length) {
			frappe.msgprint(__("No clean room is free for this stay. Ask housekeeping or move another guest."));
			return;
		}
		const different = JSON.stringify(ready.filter((r) => r.room_type !== stay.room_type).map((r) => r.name));
		const d = new frappe.ui.Dialog({
			title: __("Check In {0}", [stay.guest_name || ""]),
			fields: [
				{
					fieldname: "room",
					fieldtype: "Select",
					label: __("Room"),
					options,
					reqd: 1,
					default: stay.room && ready.some((r) => r.name === stay.room) ? stay.room : options[0].value,
				},
				{ fieldname: "upgrade_reason", fieldtype: "Data", label: __("Reason for a different room type"), depends_on: `eval:${different}.includes(doc.room)` },
				{ fieldtype: "Section Break", label: __("ID Document"), collapsible: g.id_number ? 1 : 0 },
				{ fieldname: "id_type", fieldtype: "Select", label: __("Document"), options: ["", "Passport", "National ID", "Driving Licence", "Residence Permit", "Other"], default: g.id_type },
				{ fieldname: "id_number", fieldtype: "Data", label: __("Document Number"), default: g.id_number },
				{ fieldtype: "Column Break" },
				{ fieldname: "nationality", fieldtype: "Link", options: "Country", label: __("Nationality"), default: g.nationality },
				{ fieldname: "id_expiry", fieldtype: "Date", label: __("Expires On") },
			],
			primary_action_label: __("Check In"),
			primary_action(values) {
				const guest_details = {};
				["id_type", "id_number", "nationality", "id_expiry"].forEach((f) => values[f] && (guest_details[f] = values[f]));
				frappe
					.xcall("hotel_suite.api.check_in", {
						reservation: stay.name,
						room: values.room,
						guest_details,
						upgrade_reason: values.upgrade_reason,
					})
					.then(() => {
						d.hide();
						frappe.show_alert({ message: __("{0} checked in", [stay.guest_name || stay.name]), indicator: "green" });
						after && after();
					});
			},
		});
		d.show();
	});
};

// ---------------------------------------------------------------- check-out
hotel.check_out = function (stay, after) {
	frappe.xcall("hotel_suite.api.check_out_summary", { reservation: stay.name }).then((r) => {
		const due = (r.folios || []).filter((f) => Math.abs(flt(f.balance)) >= 0.005);
		const finish = () =>
			frappe.xcall("hotel_suite.api.check_out", { reservation: stay.name }).then((result) => {
				frappe.show_alert({
					message: result.early ? __("Checked out early; the stay was shortened.") : __("Checked out"),
					indicator: "green",
				});
				after && after();
			});
		if (!due.length) {
			frappe.confirm(__("Check out {0}? All folios are settled.", [stay.guest_name || stay.name]), finish);
			return;
		}
		const methods = (r.payment_methods || []).map((m) => m.name);
		const fields = [];
		due.forEach((f, i) => {
			fields.push(
				{ fieldtype: "Section Break", label: __("Folio {0} · {1}", [f.folio_window, f.bill_to_name || ""]) },
				{ fieldname: `info_${i}`, fieldtype: "HTML", options: `<p>${__("Balance")}: <b>${hotel.money(f.balance)}</b> · <a href="/desk/guest-folio/${encodeURIComponent(f.name)}">${hotel.escape(f.name)}</a></p>` },
				{ fieldname: `method_${i}`, fieldtype: "Select", label: __("Payment Method"), options: methods, default: f.bill_to === "Company" ? "Direct Bill" : methods[0] },
				{ fieldtype: "Column Break" },
				{ fieldname: `amount_${i}`, fieldtype: "Currency", label: __("Amount"), default: f.balance },
				{ fieldname: `reference_${i}`, fieldtype: "Data", label: __("Reference") }
			);
		});
		const d = new frappe.ui.Dialog({
			title: __("Settle and Check Out"),
			fields,
			size: "large",
			primary_action_label: __("Take Payments and Check Out"),
			async primary_action(values) {
				for (let i = 0; i < due.length; i++) {
					if (!flt(values[`amount_${i}`])) continue;
					await frappe.xcall("hotel_suite.api.add_payment", {
						folio: due[i].name,
						payment_method: values[`method_${i}`],
						amount: values[`amount_${i}`],
						reference: values[`reference_${i}`],
					});
				}
				d.hide();
				finish();
			},
		});
		d.show();
	});
};

// ---------------------------------------------------------------- cancel, no-show, move
hotel.cancel_dialog = function (stay, after) {
	frappe.xcall("hotel_suite.api.cancellation_quote", { reservation: stay.name }).then((q) => {
		const d = new frappe.ui.Dialog({
			title: __("Cancel Booking {0}", [stay.name]),
			fields: [
				{
					fieldname: "info",
					fieldtype: "HTML",
					options: `<p>${hotel.escape(q.policy || "")}</p><p>${__("Cancellation fee now")}: <b>${hotel.money(q.fee)}</b> · ${__("Paid in advance")}: ${hotel.money(q.paid)}</p>`,
				},
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				{ fieldname: "waive_fee", fieldtype: "Check", label: __("Waive the fee (managers)"), hidden: !(q.fee && hotel.can()) },
			],
			primary_action_label: __("Cancel Booking"),
			primary_action(values) {
				frappe
					.xcall("hotel_suite.api.cancel_reservation", { reservation: stay.name, reason: values.reason, waive_fee: values.waive_fee ? 1 : 0 })
					.then((r) => {
						d.hide();
						frappe.show_alert({ message: r.fee ? __("Cancelled; fee of {0} posted", [hotel.money(r.fee)]) : __("Cancelled"), indicator: "orange" });
						after && after();
					});
			},
		});
		d.show();
	});
};

hotel.no_show = function (stay, after) {
	frappe.confirm(__("Mark {0} as a no-show? The policy's no-show fee is posted to the folio.", [stay.guest_name || stay.name]), () =>
		frappe.xcall("hotel_suite.api.mark_no_show", { reservation: stay.name }).then((r) => {
			frappe.show_alert({ message: __("No-show; fee {0}", [hotel.money(r.fee)]), indicator: "orange" });
			after && after();
		})
	);
};

hotel.move_room_dialog = function (stay, after) {
	hotel.room_options(stay, true).then((rooms) => {
		const ready = rooms.filter((r) => r.ready && r.name !== stay.room);
		if (!ready.length) {
			frappe.msgprint(__("No clean room is free for the rest of this stay."));
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __("Move Room"),
			fields: [
				{ fieldname: "room", fieldtype: "Select", label: __("New Room"), reqd: 1, options: ready.map((r) => ({ value: r.name, label: hotel.room_label(r) })) },
				{ fieldname: "reason", fieldtype: "Data", label: __("Reason"), reqd: 1 },
				{ fieldname: "charge_new_type", fieldtype: "Check", label: __("Charge the new room type from tonight") },
			],
			primary_action_label: __("Move"),
			primary_action(values) {
				frappe.xcall("hotel_suite.api.move_room", { reservation: stay.name, ...values, charge_new_type: values.charge_new_type ? 1 : 0 }).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Guest moved"), indicator: "green" });
					after && after();
				});
			},
		});
		d.show();
	});
};

// ---------------------------------------------------------------- folio postings
hotel.post_charge_dialog = function (folio, after) {
	const d = new frappe.ui.Dialog({
		title: __("Post a Charge"),
		fields: [
			{
				fieldname: "charge_code",
				fieldtype: "Link",
				options: "Charge Code",
				label: __("Charge"),
				reqd: 1,
				// room and city-tax charges are the night audit's; night auditors and managers may still post them
				get_query: () =>
					hotel.can("Night Auditor")
						? { filters: { is_active: 1 } }
						: { filters: { is_active: 1, allow_manual_posting: 1 } },
				onchange() {
					const code = d.get_value("charge_code");
					code && frappe.db.get_value("Charge Code", code, "default_rate").then((r) => d.set_value("rate", (r.message || {}).default_rate || 0));
				},
			},
			{ fieldname: "description", fieldtype: "Data", label: __("Description") },
			{ fieldtype: "Column Break" },
			{ fieldname: "qty", fieldtype: "Float", label: __("Qty"), default: 1 },
			{ fieldname: "rate", fieldtype: "Currency", label: __("Price") },
			{ fieldname: "reference", fieldtype: "Data", label: __("Reference (check / docket)") },
		],
		primary_action_label: __("Post"),
		primary_action(values) {
			frappe.xcall("hotel_suite.api.post_charge", { folio, ...values }).then((r) => {
				d.hide();
				frappe.show_alert({ message: __("Posted. Balance {0}", [hotel.money(r.balance)]), indicator: "green" });
				after && after();
			});
		},
	});
	d.show();
};

hotel.payment_dialog = function (folio, balance, after) {
	const d = new frappe.ui.Dialog({
		title: __("Take a Payment"),
		fields: [
			{ fieldname: "payment_method", fieldtype: "Link", options: "Hotel Payment Method", label: __("Payment Method"), reqd: 1, get_query: () => ({ filters: { is_active: 1 } }) },
			{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), reqd: 1, default: balance > 0 ? balance : null, description: __("Negative for a refund.") },
			{ fieldtype: "Column Break" },
			{ fieldname: "reference", fieldtype: "Data", label: __("Reference") },
			{ fieldname: "description", fieldtype: "Data", label: __("Note") },
		],
		primary_action_label: __("Save Payment"),
		primary_action(values) {
			frappe.xcall("hotel_suite.api.add_payment", { folio, ...values }).then((r) => {
				d.hide();
				frappe.show_alert({ message: __("Payment saved. Balance {0}", [hotel.money(r.balance)]), indicator: "green" });
				after && after();
			});
		},
	});
	d.show();
};

// ---------------------------------------------------------------- live notifications
$(document).on("app_ready", function () {
	if (!frappe.realtime || hotel._listening) return;
	hotel._listening = true;
	frappe.realtime.on("hotel_alert", (data) => {
		const link =
			data.doctype && data.name
				? ` <a href="/desk/${frappe.router.slug(data.doctype)}/${encodeURIComponent(data.name)}">${__("Open")}</a>`
				: "";
		frappe.show_alert({ message: hotel.escape(data.subject) + link, indicator: "blue" }, 12);
	});
});
