// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Night Audit", {
	onload(frm) {
		if (frm.is_new() && !frm.doc.property) {
			frappe.db.get_single_value("HotelSuite Settings", "default_property").then((p) => p && frm.set_value("property", p));
		}
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Run Checks"), () => frm.trigger("run_checks")).addClass("btn-primary");
			if (!frm.is_new()) frm.trigger("run_checks");
		}
		if (frm.doc.docstatus === 1) {
			frm.get_field("checks_html").$wrapper.html(
				`<pre class="hs-audit-log">${hotel.escape(frm.doc.audit_log || "")}</pre>`
			);
			if (frm.fields_dict.journal_entry && !frm.doc.journal_entry && hotel.can()) {
				frm.add_custom_button(__("Book in Accounts"), () =>
					frappe.xcall("hotel_suite.api.make_journal_entry", { night_audit_name: frm.doc.name }).then((je) => {
						frm.reload_doc();
						frappe.set_route("Form", "Journal Entry", je);
					})
				);
			}
			frm.add_custom_button(__("Daily Statistics"), () => frappe.set_route("query-report", "Hotel Daily Statistics"));
		}
	},

	property(frm) {
		frm.doc.docstatus === 0 && frm.trigger("run_checks");
	},

	run_checks(frm) {
		if (!frm.doc.property) return;
		frappe.xcall("hotel_suite.api.night_audit_preview", { property: frm.doc.property }).then((p) => {
			frm.audit_preview = p;
			const list = (items, cls) => items.map((t) => `<li class="${cls}">${hotel.escape(t)}</li>`).join("");
			const rows = (items, fn) => (items.length ? `<ul>${items.map(fn).join("")}</ul>` : "");
			frm.get_field("checks_html").$wrapper.html(`
				<div class="hs-audit-checks">
					<p><b>${__("Closing {0}", [hotel.date(p.business_date)])}</b> · ${__("{0} guests in house; the next business date will be {1}.", [p.in_house, hotel.date(p.next_business_date)])}</p>
					${p.blocking.length ? `<ul>${list(p.blocking, "text-danger")}</ul>` : `<p class="text-success">${__("Nothing stops the audit.")}</p>`}
					${p.warnings.length ? `<ul>${list(p.warnings, "text-warning")}</ul>` : ""}
					${rows(p.arrivals, (a) => `<li><a href="/desk/room-reservation/${encodeURIComponent(a.name)}">${hotel.escape(a.name)}</a> · ${hotel.escape(a.guest_name)} · ${__(a.status)} · ${__("arrival {0}", [hotel.date(a.arrival_date)])}</li>`)}
					${rows(p.departures, (a) => `<li><a href="/desk/room-reservation/${encodeURIComponent(a.name)}">${hotel.escape(a.name)}</a> · ${hotel.escape(a.guest_name)} · ${__("due out {0}", [hotel.date(a.departure_date)])}</li>`)}
				</div>`);
		});
	},

	before_submit(frm) {
		if (frm.audit_preview && !frm.audit_preview.can_run) {
			frappe.throw(__("Clear the items in red first."));
		}
	},
});
