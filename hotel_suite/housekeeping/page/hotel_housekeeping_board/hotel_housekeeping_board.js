// Housekeeping Board: every room as a tile coloured by its housekeeping status, with who is in it, who is
// arriving, today's task and its attendant. Tap a room to start or finish its task, inspect it, change its
// status or reassign it. Supervisors plan the day's tasks and share them between attendants here. Room
// attendants only see their own rooms. Updates arrive live from the front desk and other attendants.
frappe.pages["hotel-housekeeping-board"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Housekeeping Board"), single_column: true });
	wrapper.board = new hotel.HousekeepingBoard(page);
};

frappe.pages["hotel-housekeeping-board"].on_page_show = function (wrapper) {
	wrapper.board && wrapper.board.show();
};

frappe.pages["hotel-housekeeping-board"].on_page_hide = function (wrapper) {
	wrapper.board && wrapper.board.hide();
};

frappe.provide("hotel");

hotel.HousekeepingBoard = class HousekeepingBoard {
	constructor(page) {
		this.page = page;
		this.data = null;
		this.supervisor = hotel.can("Housekeeping Supervisor");
		this.front_office = hotel.can("Front Desk Agent", "Night Auditor");
		this.property = page.add_field({
			fieldname: "property",
			label: __("Property"),
			fieldtype: "Link",
			options: "Hotel Property",
			change: () => this.refresh(),
		});
		this.filter = page.add_field({
			fieldname: "filter",
			label: __("Show"),
			fieldtype: "Select",
			options: [
				{ value: "", label: __("All rooms") },
				{ value: "Dirty", label: __("Dirty") },
				{ value: "Cleaning", label: __("Cleaning") },
				{ value: "Clean", label: __("Clean") },
				{ value: "Inspected", label: __("Inspected") },
				{ value: "departing", label: __("Departures") },
				{ value: "arriving", label: __("Arrivals") },
				{ value: "tasks", label: __("Open tasks") },
			],
			change: () => this.render(),
		});
		this.attendant = page.add_field({
			fieldname: "attendant",
			label: __("Attendant"),
			fieldtype: "Link",
			options: "Housekeeping Attendant",
			change: () => this.render(),
		});
		if (this.supervisor) {
			page.set_primary_action(__("Plan Today"), () => this.plan(), "list");
			page.add_inner_button(__("Share Rooms"), () => this.share());
		}
		page.add_inner_button(__("Task List"), () => frappe.set_route("List", "Housekeeping Task"));
		page.add_menu_item(__("Out of Order Rooms"), () => frappe.set_route("List", "Room Block", { status: "Active" }));
		page.add_menu_item(__("Lost and Found"), () => frappe.set_route("List", "Lost and Found Item"));
		this.$body = $(`<div class="hs-board">
			<div class="hs-board__summary"></div>
			<div class="hs-board__layout">
				<div class="hs-board__floors"></div>
				<div class="hs-board__side"><div class="hs-panel"><div class="hs-panel__head">${__("Attendants")}</div><div class="hs-board__attendants"></div></div></div>
			</div>
		</div>`).appendTo(page.main);
		this.$body.on("click", ".hs-tile", (ev) => this.room_actions($(ev.currentTarget).data("room")));
		this.$body.on("click", "[data-attendant]", (ev) => {
			this.attendant.set_value($(ev.currentTarget).data("attendant"));
		});
		this._on_update = () => {
			clearTimeout(this._debounce);
			this._debounce = setTimeout(() => this.refresh(), 500);
		};
	}

	show() {
		["hotel_housekeeping_update", "hotel_rack_update"].forEach((ev) => frappe.realtime.on(ev, this._on_update));
		this.refresh();
	}

	hide() {
		["hotel_housekeeping_update", "hotel_rack_update"].forEach((ev) => frappe.realtime.off(ev, this._on_update));
	}

	refresh() {
		return frappe.xcall("hotel_suite.api.get_housekeeping_board", { property: this.property.get_value() || null }).then((data) => {
			this.data = data;
			this.render();
		});
	}

	open_task(room) {
		return (room.tasks || []).find((t) => ["Pending", "In Progress", "Done"].includes(t.status));
	}

	visible(room) {
		const f = this.filter.get_value();
		const who = this.attendant.get_value();
		if (this.data.own_tasks_only && !room.tasks.length) return false;
		if (who && !room.tasks.some((t) => t.attendant === who)) return false;
		if (!f) return true;
		if (f === "departing") return room.departing;
		if (f === "arriving") return room.arriving;
		if (f === "tasks") return !!this.open_task(room);
		return room.housekeeping_status === f;
	}

	render() {
		if (!this.data) return;
		const e = hotel.escape;
		const rooms = this.data.rooms;
		const count = (fn) => rooms.filter(fn).length;
		const chip = (label, n, cls) => `<span class="hs-chip ${cls || ""}"><b>${n}</b> ${label}</span>`;
		this.$body.find(".hs-board__summary").html(
			`<span class="hs-chip">${__("Business date {0}", [hotel.date(this.data.business_date)])}</span>` +
				["Dirty", "Cleaning", "Clean", "Inspected"].map((s) => chip(__(s), count((r) => r.housekeeping_status === s), `hs-hk--${frappe.scrub(s)}`)).join("") +
				chip(__("Occupied"), count((r) => r.occupancy_status === "Occupied")) +
				chip(__("Departures"), count((r) => r.departing)) +
				chip(__("Arrivals"), count((r) => r.arriving)) +
				chip(__("Out of Order"), count((r) => r.service_status === "Out of Order"), "hs-block")
		);
		const floors = {};
		rooms.filter((r) => this.visible(r)).forEach((r) => (floors[r.floor || 0] = floors[r.floor || 0] || []).push(r));
		const html = Object.keys(floors)
			.sort((a, b) => cint(a) - cint(b))
			.map((floor) => {
				const tiles = floors[floor]
					.map((r) => {
						const task = this.open_task(r);
						const task_line = task
							? `<div class="hs-tile__task">${e(__(task.task_type))} · ${e(__(task.status))}${task.attendant ? ` · ${e(task.attendant)}` : ""}${task.priority === "High" ? ' <span class="hs-badge is-alert">!</span>' : ""}</div>`
							: "";
						const ooo = r.service_status !== "In Service" ? `<span class="hs-badge is-alert">${e(__(r.service_status))}</span>` : "";
						return `<div class="hs-tile hs-hk--${frappe.scrub(r.housekeeping_status)}" data-room="${e(r.name)}">
							<div class="hs-tile__head"><b>${e(r.room_number)}</b> <span class="small">${r.occupancy_status === "Occupied" ? __("Occupied") : __("Vacant")}</span>
								${r.vip ? '<span class="hs-vip">★</span>' : ""}${ooo}</div>
							<div class="small">${e(r.situation || "")}</div>
							${r.guest && !this.data.own_tasks_only ? `<div class="small text-muted">${e(r.guest)}</div>` : ""}
							${task_line}
						</div>`;
					})
					.join("");
				return `<div class="hs-board__floor"><div class="hs-board__floor-head">${__("Floor {0}", [floor])}</div><div class="hs-board__tiles">${tiles}</div></div>`;
			})
			.join("");
		this.$body.find(".hs-board__floors").html(html || `<div class="text-muted hs-empty">${__("No rooms to show.")}</div>`);
		this.$body.find(".hs-board__attendants").html(
			(this.data.attendants || [])
				.map(
					(a) => `<div class="hs-attendant ${a.on_duty ? "" : "is-off"}" data-attendant="${e(a.name)}">
						<span class="hs-dot" style="background:${e(a.color || "#94a3b8")}"></span> ${e(a.name)}
						<span class="text-muted small">${a.on_duty ? __("{0} of {1} done", [a.done, a.tasks]) : __("off duty")}</span></div>`
				)
				.join("") || `<div class="text-muted small">${__("Add Housekeeping Attendants to share rooms.")}</div>`
		);
	}

	room_actions(room_name) {
		const r = this.data.rooms.find((x) => x.name === room_name);
		if (!r) return;
		const task = this.open_task(r);
		const actions = [];
		const run = (method, args) => frappe.xcall(`hotel_suite.api.${method}`, args).then(() => this.refresh());
		if (task) {
			if (task.status === "Pending") actions.push([__("Start Cleaning"), () => run("start_task", { task: task.name })]);
			if (["Pending", "In Progress"].includes(task.status)) {
				actions.push([__("Finished"), () => run("finish_task", { task: task.name })]);
				actions.push([__("Add Minibar / Notes"), () => frappe.set_route("Form", "Housekeeping Task", task.name)]);
			}
			if (task.status === "Done" && this.supervisor) {
				actions.push([__("Passed Inspection"), () => run("inspect_task", { task: task.name, passed: 1 })]);
				actions.push([
					__("Failed Inspection"),
					() =>
						frappe.prompt({ fieldname: "notes", fieldtype: "Small Text", label: __("What needs redoing?"), reqd: 1 }, (v) =>
							run("inspect_task", { task: task.name, passed: 0, notes: v.notes })
						),
				]);
			}
			if (this.supervisor && ["Pending", "In Progress"].includes(task.status)) {
				actions.push([
					__("Reassign"),
					() =>
						frappe.prompt({ fieldname: "attendant", fieldtype: "Link", options: "Housekeeping Attendant", label: __("Attendant") }, (v) =>
							run("assign_task", { task: task.name, attendant: v.attendant || null })
						),
				]);
			}
		}
		if (this.supervisor || this.front_office) {
			["Dirty", "Clean", "Inspected"]
				.filter((s) => s !== r.housekeeping_status && (s !== "Inspected" || this.supervisor))
				.forEach((s) => actions.push([__("Mark {0}", [__(s)]), () => run("set_room_status", { room: r.name, status: s })]));
			actions.push([__("Report Out of Order"), () => frappe.new_doc("Room Block", { room: r.name })]);
		}
		actions.push([__("Report Lost Property"), () => frappe.new_doc("Lost and Found Item", { room: r.name })]);
		const d = new frappe.ui.Dialog({
			title: __("Room {0}", [r.room_number]),
			fields: [
				{
					fieldname: "info",
					fieldtype: "HTML",
					options: `<p>${hotel.pill(r.housekeeping_status)} ${hotel.pill(r.occupancy_status)} ${r.service_status !== "In Service" ? hotel.pill(r.service_status) : ""}</p>
						<p>${hotel.escape(r.room_type)} · ${hotel.escape(r.situation || "")}</p>
						${task && task.guest_request ? `<p class="text-muted">${__("Guest request")}: ${hotel.escape(task.guest_request)}</p>` : ""}
						<div class="hs-actions"></div>`,
				},
			],
		});
		const $actions = d.$wrapper.find(".hs-actions");
		actions.forEach(([label, fn], i) =>
			$(`<button class="btn btn-sm ${i === 0 ? "btn-primary" : "btn-default"}">${label}</button>`)
				.appendTo($actions)
				.on("click", () => {
					d.hide();
					fn();
				})
		);
		d.show();
	}

	plan() {
		frappe
			.xcall("hotel_suite.api.generate_housekeeping_tasks", { property: this.property.get_value() || null })
			.then((n) => {
				frappe.show_alert({ message: __("{0} tasks created", [n]), indicator: "green" });
				this.refresh();
			});
	}

	share() {
		frappe.xcall("hotel_suite.api.assign_housekeeping_tasks", { property: this.property.get_value() || null }).then((n) => {
			frappe.show_alert({ message: __("{0} rooms shared between attendants", [n]), indicator: "green" });
			this.refresh();
		});
	}
};
