// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Rate Plan", {
	setup(frm) {
		frm.set_query("derived_from", () => ({ filters: { name: ["!=", frm.doc.name], is_active: 1 } }));
		frm.set_query("charge_code", "inclusions", () => ({ filters: { is_active: 1, charge_group: ["not in", ["Room", "City Tax"]] } }));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Preview Prices"), () => frm.trigger("preview"));
	},

	preview(frm) {
		const d = new frappe.ui.Dialog({
			title: __("Preview Prices: {0}", [frm.doc.name]),
			size: "large",
			fields: [
				{ fieldname: "room_type", fieldtype: "Link", options: "Room Type", label: __("Room Type"), reqd: 1 },
				{ fieldname: "arrival_date", fieldtype: "Date", label: __("Arrival"), reqd: 1, default: frappe.datetime.get_today() },
				{ fieldname: "nights", fieldtype: "Int", label: __("Nights"), default: 7 },
				{ fieldtype: "Column Break" },
				{ fieldname: "adults", fieldtype: "Int", label: __("Adults"), default: 2 },
				{ fieldname: "children", fieldtype: "Int", label: __("Children"), default: 0 },
				{ fieldtype: "Section Break" },
				{ fieldname: "result", fieldtype: "HTML" },
			],
			primary_action_label: __("Show"),
			primary_action(values) {
				frappe
					.xcall("hotel_suite.api.quote", {
						rate_plan: frm.doc.name,
						room_type: values.room_type,
						arrival_date: values.arrival_date,
						departure_date: frappe.datetime.add_days(values.arrival_date, values.nights || 1),
						adults: values.adults || 1,
						children: values.children || 0,
					})
					.then((q) => {
						const rows = q.nights
							.map((n) => `<tr><td>${hotel.date(n.night)}</td><td>${n.closed ? __("Closed") : hotel.money(n.rate)}</td><td>${n.package_amount ? hotel.money(n.package_amount) : ""}</td></tr>`)
							.join("");
						d.fields_dict.result.$wrapper.html(`
							<table class="table table-bordered table-sm">
								<thead><tr><th>${__("Night")}</th><th>${__("Rate")}</th><th>${__("Packages on Top")}</th></tr></thead>
								<tbody>${rows}</tbody>
							</table>
							<p><b>${__("Total")}: ${hotel.money(q.total)}</b> · ${__("Average")}: ${hotel.money(q.average)}</p>
							${(q.problems || []).map((p) => `<p class="text-danger">${p}</p>`).join("")}
							<p class="text-muted">${hotel.escape(q.policy || "")}</p>`);
					});
			},
		});
		d.show();
	},
});
