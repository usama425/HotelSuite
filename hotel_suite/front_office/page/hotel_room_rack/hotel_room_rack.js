// Room Rack (tape chart): rooms down the side, days across the top, a bar for every stay. Drag a bar to another
// room (or day, before arrival) or drop an unassigned booking on a room to assign it. Free rooms per room type
// are counted for each night. Every change is checked by the server; the rack refreshes live.
frappe.pages["hotel-room-rack"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Room Rack"), single_column: true });
	wrapper.rack = new hotel.RoomRack(page);
};

frappe.pages["hotel-room-rack"].on_page_show = function (wrapper) {
	const route = frappe.get_route();
	const options = frappe.route_options || {};
	frappe.route_options = null;
	wrapper.rack && wrapper.rack.show(options.start || route[1]);
};

frappe.pages["hotel-room-rack"].on_page_hide = function (wrapper) {
	wrapper.rack && wrapper.rack.hide();
};

frappe.provide("hotel");

hotel.RoomRack = class RoomRack {
	constructor(page) {
		this.page = page;
		this.cell = 46;
		this.data = null;
		this.property = page.add_field({
			fieldname: "property",
			label: __("Property"),
			fieldtype: "Link",
			options: "Hotel Property",
			change: () => this.refresh(),
		});
		this.start = page.add_field({
			fieldname: "start",
			label: __("From"),
			fieldtype: "Date",
			change: () => this.refresh(),
		});
		this.days = page.add_field({
			fieldname: "days",
			label: __("Days"),
			fieldtype: "Select",
			options: ["7", "14", "21", "31"],
			default: "14",
			change: () => this.refresh(),
		});
		page.add_inner_button(__("Earlier"), () => this.shift(-7));
		page.add_inner_button(__("Today"), () => this.go_today());
		page.add_inner_button(__("Later"), () => this.shift(7));
		page.set_primary_action(__("New Booking"), () => this.new_booking({}), "add");
		page.add_menu_item(__("Front Desk"), () => frappe.set_route("hotel-front-desk"));
		page.add_menu_item(__("Housekeeping Board"), () => frappe.set_route("hotel-housekeeping-board"));
		page.add_menu_item(__("Calendar"), () => frappe.set_route("List", "Room Reservation", "Calendar"));

		this.$body = $(`<div class="hs-rack">
			<div class="hs-rack__legend"></div>
			<div class="hs-rack__layout">
				<div class="hs-rack__scroll"><div class="hs-rack__grid"></div></div>
				<div class="hs-rack__side">
					<div class="hs-panel"><div class="hs-panel__head">${__("Waiting for a Room")}</div><div class="hs-rack__unassigned"></div></div>
				</div>
			</div>
		</div>`).appendTo(page.main);
		this.bind();
		this._on_update = () => {
			clearTimeout(this._debounce);
			this._debounce = setTimeout(() => this.refresh(), 500);
		};
	}

	show(start) {
		if (start) this.start.set_value(start);
		["hotel_rack_update", "hotel_housekeeping_update"].forEach((ev) => frappe.realtime.on(ev, this._on_update));
		this.refresh();
	}

	hide() {
		["hotel_rack_update", "hotel_housekeeping_update"].forEach((ev) => frappe.realtime.off(ev, this._on_update));
	}

	shift(days) {
		const base = this.start.get_value() || (this.data && this.data.start) || frappe.datetime.get_today();
		this.start.set_value(frappe.datetime.add_days(base, days));
	}

	go_today() {
		const today = this.data ? this.data.business_date : frappe.datetime.get_today();
		this.start.set_value(frappe.datetime.add_days(today, -1));
	}

	refresh() {
		return frappe
			.xcall("hotel_suite.api.get_room_rack", {
				property: this.property.get_value() || null,
				start: this.start.get_value() || null,
				days: cint(this.days.get_value()) || 14,
			})
			.then((data) => {
				this.data = data;
				this.render();
			});
	}

	index_of(date) {
		return frappe.datetime.get_day_diff(date, this.data.start);
	}

	render() {
		const e = hotel.escape;
		const d = this.data;
		const W = this.cell;
		const width = d.days * W;
		const weekday = (date) => moment(date).format("dd");
		const header = d.dates
			.map((date) => {
				const cls = [date === d.business_date ? "is-today" : "", [0, 6].includes(moment(date).day()) ? "is-weekend" : ""].join(" ");
				return `<div class="hs-rack__day ${cls}" style="width:${W}px"><span>${weekday(date)}</span><b>${moment(date).format("D")}</b></div>`;
			})
			.join("");
		const counts = {};
		d.rooms.forEach((r) => (counts[r.housekeeping_status] = (counts[r.housekeeping_status] || 0) + 1));
		this.$body.find(".hs-rack__legend").html(
			["Tentative", "Confirmed", "Checked In", "Checked Out"].map((s) => `<span class="hs-chip hs-stay--${frappe.scrub(s)}">${__(s)}</span>`).join("") +
				`<span class="hs-chip hs-block">${__("Out of Order")}</span>` +
				`<span class="hs-rack__hint">${__("Business date {0}. Drag a stay to move it; click an empty day to book.", [hotel.date(d.business_date)])}</span>`
		);
		let rows = `<div class="hs-rack__row hs-rack__row--head"><div class="hs-rack__label">${__("Room")}</div><div class="hs-rack__days" style="width:${width}px">${header}</div></div>`;
		d.room_types.forEach((type) => {
			const free = type.free
				.map((n) => `<div class="hs-rack__free ${n <= 0 ? "is-full" : n <= 2 ? "is-low" : ""}" style="width:${W}px">${n}</div>`)
				.join("");
			rows += `<div class="hs-rack__row hs-rack__row--type"><div class="hs-rack__label"><b>${e(type.name)}</b> <span class="text-muted">${type.rooms}</span></div><div class="hs-rack__days" style="width:${width}px">${free}</div></div>`;
			d.rooms
				.filter((room) => room.room_type === type.name)
				.forEach((room) => {
					const cells = d.dates
						.map((date) => `<div class="hs-rack__cell ${date === d.business_date ? "is-today" : ""}" style="width:${W}px" data-room="${e(room.name)}" data-date="${date}"></div>`)
						.join("");
					const status = room.service_status !== "In Service" ? `<span class="hs-dot hs-dot--ooo" title="${e(__(room.service_status))}"></span>` : "";
					rows += `<div class="hs-rack__row" data-room="${e(room.name)}">
						<div class="hs-rack__label"><span class="hs-dot hs-dot--${frappe.scrub(room.housekeeping_status)}" title="${e(__(room.housekeeping_status))}"></span>
							<b>${e(room.room_number)}</b>${status}<span class="text-muted small"> ${room.floor ? __("fl. {0}", [room.floor]) : ""}</span></div>
						<div class="hs-rack__days" style="width:${width}px">${cells}${this.bars_for(room)}</div>
					</div>`;
				});
		});
		this.$body.find(".hs-rack__grid").html(rows);
		this.$body.find(".hs-rack__unassigned").html(
			d.unassigned.length
				? d.unassigned
						.map(
							(s) => `<div class="hs-card hs-stay--${frappe.scrub(s.status)}" draggable="true" data-stay="${e(s.name)}" data-unassigned="1">
								<b>${e(s.guest_name)}</b> ${s.vip ? '<span class="hs-vip">★</span>' : ""}<br>
								<span class="small">${e(s.room_type)} · ${hotel.date(s.arrival_date)} → ${hotel.date(s.departure_date)}</span></div>`
						)
						.join("")
				: `<div class="text-muted small">${__("Every booking in these dates has a room.")}</div>`
		);
	}

	bars_for(room) {
		const e = hotel.escape;
		const d = this.data;
		const W = this.cell;
		const max = d.days * W;
		let html = "";
		d.stays
			.filter((s) => s.room === room.name)
			.forEach((s) => {
				const a = this.index_of(s.arrival_date);
				const b = this.index_of(s.departure_date);
				const left = Math.max((a + 0.5) * W, 0);
				const right = Math.min((b + 0.5) * W, max);
				if (right <= left) return;
				const movable = ["Tentative", "Confirmed", "Checked In"].includes(s.status);
				html += `<div class="hs-bar hs-stay--${frappe.scrub(s.status)}" style="left:${left}px;width:${right - left - 2}px"
					data-stay="${e(s.name)}" ${movable ? 'draggable="true"' : ""}
					title="${e(s.guest_name)} · ${e(__(s.status))} · ${hotel.date(s.arrival_date)} → ${hotel.date(s.departure_date)}">
					${s.vip ? '<span class="hs-vip">★</span>' : ""}${e(s.guest_name)}</div>`;
			});
		d.blocks
			.filter((b) => b.room === room.name)
			.forEach((b) => {
				const left = Math.max(this.index_of(b.from_date) * W, 0);
				const right = Math.min((this.index_of(b.to_date) + 1) * W, max);
				if (right <= left) return;
				html += `<div class="hs-bar hs-block" style="left:${left}px;width:${right - left - 2}px" data-block="${e(b.name)}" title="${e(__(b.block_type))}: ${e(b.reason || "")}">${e(__(b.block_type))}</div>`;
			});
		return html;
	}

	stay(name) {
		return (this.data.stays || []).concat(this.data.unassigned || []).find((s) => s.name === name);
	}

	bind() {
		const $b = this.$body;
		$b.on("dragstart", "[data-stay][draggable]", (ev) => {
			const $el = $(ev.currentTarget);
			const name = $el.data("stay");
			const s = this.stay(name);
			let offset = 0;
			if (!$el.data("unassigned")) {
				const rowX = $el.position().left + ev.originalEvent.offsetX;
				offset = Math.floor(rowX / this.cell) - this.index_of(s.arrival_date);
			}
			this.dragging = { name, offset, unassigned: !!$el.data("unassigned") };
			ev.originalEvent.dataTransfer.setData("text/plain", name);
			ev.originalEvent.dataTransfer.effectAllowed = "move";
		});
		$b.on("dragover", ".hs-rack__cell", (ev) => {
			ev.preventDefault();
			$b.find(".is-drop").removeClass("is-drop");
			$(ev.currentTarget).closest(".hs-rack__row").addClass("is-drop");
		});
		$b.on("dragleave", ".hs-rack__grid", () => $b.find(".is-drop").removeClass("is-drop"));
		$b.on("drop", ".hs-rack__cell", (ev) => {
			ev.preventDefault();
			$b.find(".is-drop").removeClass("is-drop");
			if (!this.dragging) return;
			const cell = $(ev.currentTarget);
			this.drop(this.dragging, cell.data("room"), cell.data("date"));
			this.dragging = null;
		});
		$b.on("dragend", () => {
			this.dragging = null;
			$b.find(".is-drop").removeClass("is-drop");
		});
		$b.on("click", ".hs-bar[data-stay], .hs-card[data-stay]", (ev) => this.stay_actions($(ev.currentTarget).data("stay")));
		$b.on("click", ".hs-bar[data-block]", (ev) => frappe.set_route("Form", "Room Block", $(ev.currentTarget).data("block")));
		$b.on("click", ".hs-rack__cell", (ev) => {
			const cell = $(ev.currentTarget);
			const room = this.data.rooms.find((r) => r.name === cell.data("room"));
			this.new_booking({ room: room.name, room_type: room.room_type, arrival_date: cell.data("date") });
		});
	}

	drop(drag, room_name, date) {
		const s = this.stay(drag.name);
		if (!s) return;
		const room = this.data.rooms.find((r) => r.name === room_name);
		let arrival = drag.unassigned || s.status === "Checked In" ? s.arrival_date : frappe.datetime.add_days(date, -drag.offset);
		if (room_name === s.room && arrival === s.arrival_date) return;
		const changes = [];
		if (room_name !== s.room) changes.push(__("room {0}", [room.room_number]));
		if (arrival !== s.arrival_date) changes.push(__("arrival {0}", [hotel.date(arrival)]));
		const go = (reason) =>
			frappe
				.xcall("hotel_suite.api.rack_move", { reservation: s.name, room: room_name, arrival_date: arrival, reason })
				.then(() => {
					frappe.show_alert({ message: __("{0} moved", [s.guest_name]), indicator: "green" });
					this.refresh();
				})
				.catch(() => this.refresh());
		const different_type = room.room_type !== s.room_type;
		if (s.status === "Checked In" || different_type) {
			frappe.prompt(
				{
					fieldname: "reason",
					fieldtype: "Data",
					label: different_type ? __("Reason for the {0} room (the booked {1} is still charged)", [room.room_type, s.room_type]) : __("Reason for the move"),
					reqd: 1,
				},
				(v) => go(v.reason),
				__("Move {0} to {1}", [s.guest_name, changes.join(", ")])
			);
		} else {
			frappe.confirm(__("Move {0} to {1}?", [hotel.escape(s.guest_name), changes.join(", ")]), () => go(null));
		}
	}

	stay_actions(name) {
		const s = this.stay(name);
		if (!s) return;
		const stay = { ...s, property: this.property.get_value() || null };
		frappe.db.get_value("Room Reservation", name, ["property", "guest"]).then((r) => {
			Object.assign(stay, r.message || {});
			const reload = () => this.refresh();
			const today = this.data.business_date;
			const actions = [[__("Open Booking"), () => frappe.set_route("Form", "Room Reservation", name)]];
			if (["Tentative", "Confirmed"].includes(s.status) && s.arrival_date === today) actions.push([__("Check In"), () => hotel.check_in_dialog(stay, reload)]);
			if (["Tentative", "Confirmed"].includes(s.status)) actions.push([__("Assign Room"), () => hotel.assign_room_dialog(stay, reload)]);
			if (s.status === "Checked In") {
				actions.push([__("Check Out"), () => hotel.check_out(stay, reload)]);
				actions.push([__("Move Room"), () => hotel.move_room_dialog(stay, reload)]);
			}
			const d = new frappe.ui.Dialog({
				title: `${s.guest_name}`,
				fields: [
					{
						fieldname: "info",
						fieldtype: "HTML",
						options: `<p>${hotel.pill(s.status)} ${hotel.escape(s.room_type)} · ${hotel.date(s.arrival_date)} → ${hotel.date(s.departure_date)} (${s.nights} ${__("nights")})</p>
							<p>${__("{0} adults, {1} children", [s.adults, s.children])}${s.company ? " · " + hotel.escape(s.company) : ""}${s.booking_channel ? " · " + hotel.escape(s.booking_channel) : ""}</p>
							${s.special_requests ? `<p class="text-muted">${hotel.escape(s.special_requests)}</p>` : ""}
							<div class="hs-actions"></div>`,
					},
				],
			});
			const $actions = d.$wrapper.find(".hs-actions");
			actions.forEach(([label, fn], i) =>
				$(`<button class="btn btn-sm ${i === 1 ? "btn-primary" : "btn-default"}">${label}</button>`)
					.appendTo($actions)
					.on("click", () => {
						d.hide();
						fn();
					})
			);
			d.show();
		});
	}

	new_booking(values) {
		const arrival = values.arrival_date || (this.data && this.data.business_date) || frappe.datetime.get_today();
		frappe.new_doc("Room Reservation", {
			property: this.property.get_value() || undefined,
			arrival_date: arrival,
			departure_date: frappe.datetime.add_days(arrival, 1),
			room_type: values.room_type,
			room: values.room,
		});
	}
};
