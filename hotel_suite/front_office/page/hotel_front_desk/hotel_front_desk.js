// Front Desk: today's arrivals, the guests in house and today's departures, with folio balances and room
// readiness, plus the day's numbers. Every card has its next action (assign a room, check in, check out...).
frappe.pages["hotel-front-desk"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Front Desk"), single_column: true });
	wrapper.desk = new hotel.FrontDesk(page);
};

frappe.pages["hotel-front-desk"].on_page_show = function (wrapper) {
	wrapper.desk && wrapper.desk.show();
};

frappe.pages["hotel-front-desk"].on_page_hide = function (wrapper) {
	wrapper.desk && wrapper.desk.hide();
};

frappe.provide("hotel");

hotel.FrontDesk = class FrontDesk {
	constructor(page) {
		this.page = page;
		this.data = null;
		this.property = page.add_field({
			fieldname: "property",
			label: __("Property"),
			fieldtype: "Link",
			options: "Hotel Property",
			change: () => this.refresh(),
		});
		this.search = page.add_field({
			fieldname: "search",
			label: __("Find guest or room"),
			fieldtype: "Data",
			change: () => this.render(),
		});
		page.set_primary_action(__("Walk-in"), () => this.walk_in(), "add");
		page.add_inner_button(__("Room Rack"), () => frappe.set_route("hotel-room-rack"));
		page.add_inner_button(__("Housekeeping"), () => frappe.set_route("hotel-housekeeping-board"));
		page.add_inner_button(__("Night Audit"), () => frappe.new_doc("Night Audit", { property: this.property.get_value() || undefined }));
		this.$body = $(`<div class="hs-desk">
			<div class="hs-kpis"></div>
			<div class="hs-desk__columns">
				<div class="hs-panel"><div class="hs-panel__head">${__("Arrivals")}</div><div class="hs-desk__arrivals"></div></div>
				<div class="hs-panel"><div class="hs-panel__head">${__("In House")}</div><div class="hs-desk__in-house"></div></div>
				<div class="hs-panel"><div class="hs-panel__head">${__("Departures")}</div><div class="hs-desk__departures"></div></div>
			</div>
		</div>`).appendTo(page.main);
		this.$body.on("click", "[data-action]", (ev) => {
			const $btn = $(ev.currentTarget);
			this.act($btn.data("action"), $btn.closest("[data-stay]").data("stay"));
		});
		this._on_update = () => {
			clearTimeout(this._debounce);
			this._debounce = setTimeout(() => this.refresh(), 500);
		};
	}

	show() {
		["hotel_rack_update", "hotel_housekeeping_update"].forEach((ev) => frappe.realtime.on(ev, this._on_update));
		this.refresh();
	}

	hide() {
		["hotel_rack_update", "hotel_housekeeping_update"].forEach((ev) => frappe.realtime.off(ev, this._on_update));
	}

	refresh() {
		return frappe.xcall("hotel_suite.api.get_front_desk", { property: this.property.get_value() || null }).then((data) => {
			this.data = data;
			this.render();
		});
	}

	find(name) {
		const d = this.data;
		return d.arrivals.concat(d.in_house).find((s) => s.name === name);
	}

	matches(s) {
		const q = (this.search.get_value() || "").toLowerCase().trim();
		if (!q) return true;
		return [s.guest_name, s.room_number, s.name, s.company].some((v) => (v || "").toLowerCase().includes(q));
	}

	render() {
		if (!this.data) return;
		const d = this.data;
		const st = d.stats;
		const kpi = (label, value, cls = "") => `<div class="hs-kpi ${cls}"><div class="hs-kpi__value">${value}</div><div class="hs-kpi__label">${label}</div></div>`;
		this.$body.find(".hs-kpis").html(
			kpi(__("Business Date"), hotel.date(d.business_date)) +
				kpi(__("Occupancy"), `${st.occupancy}%`) +
				kpi(__("Rooms Occupied"), `${st.occupied} / ${st.rooms}`) +
				kpi(__("Arrivals to Check In"), st.arrivals, st.arrivals ? "is-warn" : "") +
				kpi(__("Departures to Check Out"), st.departures, st.departures ? "is-warn" : "") +
				kpi(__("Vacant and Ready"), st.vacant_ready) +
				kpi(__("Dirty"), st.dirty, st.dirty ? "is-alert" : "") +
				kpi(__("Out of Order"), st.out_of_order)
		);
		const late = (s) => s.arrival_date < d.business_date;
		this.$body.find(".hs-desk__arrivals").html(
			this.cards(d.arrivals.filter((s) => this.matches(s)), (s) => {
				const room = s.room
					? `${__("Room")} <b>${hotel.escape(s.room_number)}</b> ${s.room_ready ? `<span class="text-success">${__("ready")}</span>` : `<span class="text-danger">${__(s.room_status || "")}</span>`}`
					: `<span class="text-danger">${__("No room yet")}</span>`;
				const deposit = flt(s.deposit_required) > flt(s.deposit_paid) + 0.005 ? `<span class="hs-badge is-alert">${__("Deposit due")}</span>` : "";
				const online = s.online_check_in ? `<span class="hs-badge is-ok">${__("Checked in online")}</span>` : "";
				const actions = late(s)
					? [["no_show", __("No-Show")], ["open", __("Open")]]
					: [s.room ? ["check_in", __("Check In")] : ["assign", __("Assign Room")], ["open", __("Open")]];
				return {
					meta: `${room} · ${hotel.escape(s.room_type)} · ${s.nights} ${__("nights")}${s.eta ? " · " + __("ETA {0}", [String(s.eta).slice(0, 5)]) : ""}${late(s) ? ` · <span class="text-danger">${__("was due {0}", [hotel.date(s.arrival_date)])}</span>` : ""}`,
					badges: deposit + online,
					actions,
				};
			})
		);
		this.$body.find(".hs-desk__in-house").html(
			this.cards(d.in_house.filter((s) => this.matches(s) && s.departure_date > d.business_date), (s) => ({
				meta: `${__("Room")} <b>${hotel.escape(s.room_number)}</b> · ${__("until {0}", [hotel.date(s.departure_date)])} · ${__("balance")} <b>${hotel.money(s.balance)}</b>`,
				actions: [["charge", __("Post Charge")], ["pay", __("Payment")], ["move", __("Move")], ["open", __("Open")]],
			}))
		);
		this.$body.find(".hs-desk__departures").html(
			this.cards(d.departures.filter((s) => this.matches(s)), (s) => ({
				meta: `${__("Room")} <b>${hotel.escape(s.room_number)}</b> · ${__("balance")} <b>${hotel.money(s.balance)}</b>`,
				actions: [["check_out", __("Check Out")], ["pay", __("Payment")], ["open", __("Open")]],
			}))
		);
	}

	cards(stays, describe) {
		if (!stays.length) return `<div class="text-muted small hs-empty">${__("Nobody here.")}</div>`;
		return stays
			.map((s) => {
				const info = describe(s);
				const buttons = info.actions
					.map(([action, label], i) => `<button class="btn btn-xs ${i === 0 ? "btn-primary" : "btn-default"}" data-action="${action}">${label}</button>`)
					.join("");
				return `<div class="hs-card" data-stay="${hotel.escape(s.name)}">
					<div class="hs-card__title"><b>${hotel.escape(s.guest_name)}</b> ${s.vip ? `<span class="hs-vip">★ ${hotel.escape(s.vip)}</span>` : ""}
						${s.company ? `<span class="text-muted small">${hotel.escape(s.company)}</span>` : ""}</div>
					<div class="small">${info.meta}</div>
					${info.badges ? `<div>${info.badges}</div>` : ""}
					${s.special_requests ? `<div class="small text-muted">${hotel.escape(s.special_requests)}</div>` : ""}
					<div class="hs-card__actions">${buttons}</div>
				</div>`;
			})
			.join("");
	}

	act(action, name) {
		const s = this.find(name);
		if (!s) return;
		const stay = { ...s, property: this.property.get_value() || null };
		const reload = () => this.refresh();
		const with_details = (fn) =>
			frappe.db.get_value("Room Reservation", name, ["property", "guest"]).then((r) => fn({ ...stay, ...(r.message || {}) }));
		const on_folio = (fn) =>
			frappe.xcall("hotel_suite.api.reservation_folios", { reservation: name }).then((folios) => {
				const open = folios.filter((f) => f.status === "Open");
				if (!open.length) return frappe.msgprint(__("There is no open folio."));
				fn(open[0]);
			});
		switch (action) {
			case "open":
				return frappe.set_route("Form", "Room Reservation", name);
			case "check_in":
				return with_details((x) => hotel.check_in_dialog(x, reload));
			case "assign":
				return with_details((x) => hotel.assign_room_dialog(x, reload));
			case "no_show":
				return hotel.no_show(stay, reload);
			case "check_out":
				return hotel.check_out(stay, reload);
			case "move":
				return with_details((x) => hotel.move_room_dialog(x, reload));
			case "charge":
				return on_folio((f) => hotel.post_charge_dialog(f.name, reload));
			case "pay":
				return on_folio((f) => hotel.payment_dialog(f.name, flt(f.balance), reload));
		}
	}

	walk_in() {
		const today = (this.data && this.data.business_date) || frappe.datetime.get_today();
		frappe.new_doc("Room Reservation", {
			property: this.property.get_value() || undefined,
			arrival_date: today,
			departure_date: frappe.datetime.add_days(today, 1),
			booking_channel: "Walk-in",
		});
	}
};
