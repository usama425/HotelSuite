"""Housekeeping: room status, the daily task plan, sharing rooms between attendants, task progress and
inspections, minibar charges and out-of-order rooms."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, time_diff_in_seconds

from hotel_suite.utils import calculations as calc
from hotel_suite.utils import folios as folio_utils
from hotel_suite.utils.notify import notify, rooms_changed, users_with_role
from hotel_suite.utils.permissions import is_attendant_only, require_roles
from hotel_suite.utils.settings import business_date, get_settings

HK_STATUSES = ("Dirty", "Cleaning", "Clean", "Inspected")
CLEANING_TASKS = ("Departure Clean", "Stayover Clean")


# ---------------------------------------------------------------- rooms
def set_room_status(room: str, status: str):
	if status not in HK_STATUSES:
		frappe.throw(_("Unknown housekeeping status {0}.").format(status))
	values = {"housekeeping_status": status}
	if status in ("Clean", "Inspected"):
		values["last_cleaned_on"] = now_datetime()
	frappe.db.set_value("Guest Room", room, values)
	rooms_changed(frappe.db.get_value("Guest Room", room, "property"), room=room)


def change_room_status(room: str, status: str):
	"""Status set by hand on the board (supervisors and the front desk)."""
	require_roles(
		"Housekeeping Supervisor", "Front Desk Agent", "Night Auditor", action=_("change room status")
	)
	if status == "Inspected":
		require_roles("Housekeeping Supervisor", action=_("mark rooms as inspected"))
	set_room_status(room, status)


def refresh_room_service_status(property_name: str | None = None, day=None):
	"""Out of order / out of service flags on rooms from today's blocks; finished blocks are completed."""
	properties = [property_name] if property_name else frappe.get_all("Hotel Property", pluck="name")
	for name in properties:
		today = getdate(day or business_date(name))
		rooms = frappe.get_all("Guest Room", filters={"property": name}, fields=["name", "service_status"])
		room_names = [room.name for room in rooms]
		if not room_names:
			continue
		ended = frappe.get_all(
			"Room Block",
			filters={"room": ("in", room_names), "status": "Active", "to_date": ("<", today)},
			pluck="name",
		)
		for block in ended:
			frappe.db.set_value("Room Block", block, {"status": "Completed", "returned_on": now_datetime()})
		status = {}
		for block in frappe.get_all(
			"Room Block",
			filters={
				"room": ("in", room_names),
				"status": "Active",
				"from_date": ("<=", today),
				"to_date": (">=", today),
			},
			fields=["room", "block_type"],
		):
			if block.block_type == "Out of Order" or status.get(block.room) == "Out of Order":
				status[block.room] = "Out of Order"
			else:
				status[block.room] = "Out of Service"
		changed = False
		for room in rooms:
			new = status.get(room.name, "In Service")
			if room.service_status != new:
				frappe.db.set_value("Guest Room", room.name, "service_status", new)
				changed = True
		if changed:
			rooms_changed(name)


# ---------------------------------------------------------------- planning
def task_credits(task_type: str, settings=None) -> float:
	settings = settings or get_settings()
	departure = flt(settings.departure_credits) or 1
	return {
		"Departure Clean": departure,
		"Deep Clean": departure * 2,
		"Stayover Clean": flt(settings.stayover_credits) or 0.5,
		"Turndown": 0.25,
		"Touch-up": 0.25,
		"Inspection": 0,
	}.get(task_type, 0)


def checklist_for(task_type: str, settings=None) -> list[str]:
	settings = settings or get_settings()
	if task_type in ("Departure Clean", "Deep Clean"):
		text = settings.departure_checklist
	elif task_type == "Stayover Clean":
		text = settings.stayover_checklist
	else:
		text = ""
	return [line.strip() for line in (text or "").splitlines() if line.strip()]


def room_situations(property_name: str, day) -> dict:
	"""For each room on a day: the guest in house (staying or leaving) and the guest arriving."""
	day = getdate(day)
	situations = {}
	for stay in frappe.get_all(
		"Room Reservation",
		filters={"property": property_name, "status": "Checked In", "room": ("is", "set")},
		fields=["name", "room", "guest_name", "arrival_date", "departure_date", "vip"],
	):
		situations[stay.room] = {
			"reservation": stay.name,
			"guest": stay.guest_name,
			"vip": stay.vip,
			"occupied": True,
			"departing": getdate(stay.departure_date) <= day,
			"nights_stayed": (day - getdate(stay.arrival_date)).days,
			"departure_date": stay.departure_date,
		}
	for arrival in frappe.get_all(
		"Room Reservation",
		filters={
			"property": property_name,
			"status": ("in", ("Tentative", "Confirmed")),
			"arrival_date": day,
			"room": ("is", "set"),
		},
		fields=["name", "room", "guest_name", "eta", "vip"],
	):
		situation = situations.setdefault(arrival.room, {"occupied": False, "departing": False})
		situation["arrival"] = {
			"reservation": arrival.name,
			"guest": arrival.guest_name,
			"eta": str(arrival.eta or "")[:5],
			"vip": arrival.vip,
		}
	return situations


def situation_text(situation: dict, housekeeping_status: str | None = None) -> str:
	parts = []
	if situation.get("departing"):
		parts.append(_("Due out"))
	elif situation.get("occupied"):
		parts.append(_("Stayover, night {0}").format(cint(situation.get("nights_stayed")) + 1))
	else:
		parts.append(_("Vacant") + (" " + _(housekeeping_status).lower() if housekeeping_status else ""))
	arrival = situation.get("arrival")
	if arrival:
		parts.append(_("arrival {0}").format(arrival.get("eta") or _("today")))
	if situation.get("vip") or (arrival or {}).get("vip"):
		parts.append("VIP")
	return " · ".join(parts)


def create_task(
	room: str,
	property_name: str,
	day,
	task_type: str,
	priority: str = "Normal",
	situation: str | None = None,
	reservation: str | None = None,
	note: str | None = None,
):
	task = frappe.new_doc("Housekeeping Task")
	task.update(
		{
			"property": property_name,
			"room": room,
			"task_date": getdate(day),
			"task_type": task_type,
			"priority": priority,
			"room_situation": situation,
			"reservation": reservation,
			"notes": note,
		}
	)
	task.flags.ignore_permissions = True
	task.insert()
	return task


def out_of_order_rooms(property_name: str, day) -> set:
	return set(
		frappe.db.sql_list(
			"""select b.room from `tabRoom Block` b join `tabGuest Room` r on r.name = b.room
			where r.property = %s and b.status = 'Active' and b.block_type = 'Out of Order'
				and b.from_date <= %s and b.to_date >= %s""",
			(property_name, getdate(day), getdate(day)),
		)
	)


def generate_tasks(property_name: str, day=None, assign: bool = True) -> int:
	"""Create the day's cleaning tasks: departures, stayovers (every N nights) and vacant dirty rooms."""
	settings = get_settings()
	day = getdate(day or business_date(property_name))
	situations = room_situations(property_name, day)
	blocked = out_of_order_rooms(property_name, day)
	existing = set(
		frappe.get_all(
			"Housekeeping Task",
			filters={
				"property": property_name,
				"task_date": day,
				"status": ("!=", "Cancelled"),
				"task_type": ("in", CLEANING_TASKS),
			},
			pluck="room",
		)
	)
	created = 0
	for room in frappe.get_all(
		"Guest Room",
		filters={"property": property_name, "is_active": 1},
		fields=["name", "housekeeping_status"],
		order_by="floor asc, sort_order asc, room_number asc",
	):
		if room.name in existing or room.name in blocked:
			continue
		situation = situations.get(room.name, {})
		kind = calc.plan_room_task(
			situation.get("departing", False),
			situation.get("occupied", False),
			situation.get("nights_stayed", 0),
			room.housekeeping_status,
			cint(settings.stayover_every_nights),
		)
		if not kind:
			continue
		urgent = situation.get("arrival") or situation.get("vip")
		create_task(
			room.name,
			property_name,
			day,
			kind,
			priority="High" if urgent else "Normal",
			situation=situation_text(situation, room.housekeeping_status),
			reservation=situation.get("reservation"),
		)
		created += 1
	if assign and cint(settings.auto_assign_tasks):
		assign_tasks(property_name, day)
	if created:
		rooms_changed(property_name)
	return created


def ensure_departure_clean(room: str, day, note: str | None = None) -> str:
	"""A departure clean for a room a guest has just left (an open stayover task becomes one)."""
	day = getdate(day)
	property_name = frappe.db.get_value("Guest Room", room, "property")
	open_task = frappe.db.get_value(
		"Housekeeping Task",
		{
			"room": room,
			"task_date": day,
			"task_type": ("in", CLEANING_TASKS),
			"status": ("in", ("Pending", "In Progress")),
		},
		["name", "task_type"],
		as_dict=True,
	)
	if open_task:
		if open_task.task_type != "Departure Clean":
			frappe.db.set_value(
				"Housekeeping Task",
				open_task.name,
				{
					"task_type": "Departure Clean",
					"credits": task_credits("Departure Clean"),
					"room_situation": note,
				},
			)
		return open_task.name
	arriving = frappe.db.exists(
		"Room Reservation",
		{"room": room, "status": ("in", ("Tentative", "Confirmed")), "arrival_date": day},
	)
	task = create_task(
		room,
		property_name,
		day,
		"Departure Clean",
		priority="High" if arriving else "Normal",
		situation=" · ".join(filter(None, [note, _("arrival today") if arriving else None])),
	)
	if cint(get_settings().auto_assign_tasks):
		assign_tasks(property_name, day, tasks=[task.name])
	return task.name


def assign_tasks(property_name: str, day=None, tasks: list[str] | None = None) -> int:
	"""Share unassigned pending tasks between the attendants on duty (see calculations.assign_rooms)."""
	settings = get_settings()
	day = getdate(day or business_date(property_name))
	attendants = frappe.get_all(
		"Housekeeping Attendant",
		filters={"property": property_name, "is_active": 1, "on_duty": 1},
		fields=["name", "floors", "max_credits", "user"],
	)
	if not attendants:
		return 0
	filters = {
		"property": property_name,
		"task_date": day,
		"status": "Pending",
		"attendant": ("is", "not set"),
	}
	if tasks:
		filters["name"] = ("in", tasks)
	pending = frappe.get_all(
		"Housekeeping Task", filters=filters, fields=["name", "room", "floor", "credits", "priority"]
	)
	if not pending:
		return 0
	loads = {
		row.attendant: flt(row.credits)
		for row in frappe.db.sql(
			"""select attendant, sum(credits) as credits from `tabHousekeeping Task`
			where property = %s and task_date = %s and status != 'Cancelled' and coalesce(attendant, '') != ''
			group by attendant""",
			(property_name, day),
			as_dict=True,
		)
	}
	default_limit = flt(settings.max_credits_per_attendant)
	people = [
		{
			"name": a.name,
			"floors": [f.strip() for f in (a.floors or "").replace(";", ",").split(",") if f.strip()],
			"max_credits": flt(a.max_credits) or default_limit,
		}
		for a in attendants
	]
	mapping = calc.assign_rooms([dict(task) for task in pending], people, loads)
	users = {a.name: a.user for a in attendants}
	rooms = {task.name: task.room for task in pending}
	for task_name, attendant in mapping.items():
		frappe.db.set_value(
			"Housekeeping Task", task_name, {"attendant": attendant, "attendant_user": users.get(attendant)}
		)
		frappe.db.set_value("Guest Room", rooms[task_name], "attendant", attendant)
	rooms_changed(property_name)
	return len(mapping)


def assign_task(task_name: str, attendant: str | None):
	require_roles("Housekeeping Supervisor", action=_("assign rooms"))
	task = frappe.get_doc("Housekeeping Task", task_name)
	if task.status not in ("Pending", "In Progress"):
		frappe.throw(_("Only open tasks can be reassigned."))
	task.attendant = attendant or None
	task.save()
	frappe.db.set_value("Guest Room", task.room, "attendant", attendant or None)
	return task


# ---------------------------------------------------------------- task progress
def get_task(name: str):
	task = frappe.get_doc("Housekeeping Task", name)
	task.check_permission("write")
	return task


def change_task(task, status: str, **values):
	if not calc.can_transition(calc.HOUSEKEEPING_FLOW, task.status, status):
		frappe.throw(_("A {0} task cannot become {1}.").format(_(task.status), _(status)))
	task.update(values)
	task.status = status
	task.flags.status_change = True
	task.save()
	return task


def start_task(name: str):
	task = get_task(name)
	if task.status != "Pending":
		frappe.throw(_("Only pending tasks can be started."))
	change_task(task, "In Progress", started_on=now_datetime())
	if task.task_type != "Inspection":
		set_room_status(task.room, "Cleaning")
	return task


def post_minibar(task) -> int:
	"""Charge the minibar items of a task to the folio of the guest in the room."""
	rows = [row for row in task.minibar if not cint(row.posted) and flt(row.qty) > 0]
	if not rows:
		return 0
	reservation = frappe.db.get_value("Guest Room", task.room, "current_reservation")
	if not reservation:
		frappe.throw(
			_(
				"Room {0} has no guest in house to charge the minibar to. Ask the front desk to post it."
			).format(frappe.db.get_value("Guest Room", task.room, "room_number")),
			title=_("No Guest"),
		)
	stay = frappe.get_doc("Room Reservation", reservation)
	cache = {}
	for row in rows:
		code = frappe.get_cached_doc("Charge Code", row.charge_code)
		folio = folio_utils.routed_folio(stay, code.charge_group, cache)
		folio_utils.post_charge(
			folio,
			row.charge_code,
			qty=row.qty,
			rate=row.rate,
			description=_("Minibar: {0}").format(code.charge_name),
			source="Housekeeping",
			reference=task.name,
			save=False,
		)
		row.posted = 1
	for folio in cache.values():
		folio_utils.save_folio(folio)
	return len(rows)


def finish_task(name: str):
	task = get_task(name)
	if task.status not in ("Pending", "In Progress"):
		frappe.throw(_("This task is already finished."))
	now = now_datetime()
	started = task.started_on or now
	minutes = max(round(time_diff_in_seconds(now, started) / 60), 0)
	post_minibar(task)
	change_task(task, "Done", started_on=started, completed_on=now, duration_minutes=minutes)
	set_room_status(task.room, "Inspected" if task.task_type == "Inspection" else "Clean")
	if (task.issue_reported or "").strip():
		notify(
			users_with_role("Housekeeping Supervisor", "Hotel Manager"),
			_("Room {0}: {1}").format(
				frappe.db.get_value("Guest Room", task.room, "room_number"), task.issue_reported.strip()[:100]
			),
			doctype="Housekeeping Task",
			name=task.name,
		)
	return task


def inspect_task(name: str, passed: int, notes: str | None = None):
	require_roles("Housekeeping Supervisor", action=_("inspect rooms"))
	task = get_task(name)
	if task.status != "Done":
		frappe.throw(_("Only finished tasks can be inspected."))
	values = {
		"inspected_by": frappe.session.user,
		"inspected_on": now_datetime(),
		"inspection_notes": notes,
	}
	if cint(passed):
		change_task(task, "Inspected", inspection_result="Passed", **values)
		set_room_status(task.room, "Inspected")
	else:
		change_task(
			task,
			"Pending",
			inspection_result="Failed",
			failed_inspections=cint(task.failed_inspections) + 1,
			started_on=None,
			completed_on=None,
			duration_minutes=0,
			**values,
		)
		set_room_status(task.room, calc.room_status_after("Pending", "Failed"))
		if task.attendant_user:
			notify(
				[task.attendant_user],
				_("Room {0} failed inspection: {1}").format(
					frappe.db.get_value("Guest Room", task.room, "room_number"), notes or ""
				),
				doctype="Housekeeping Task",
				name=task.name,
			)
	return task


# ---------------------------------------------------------------- board
def board(property_name: str) -> dict:
	day = business_date(property_name)
	rooms = frappe.get_all(
		"Guest Room",
		filters={"property": property_name, "is_active": 1},
		fields=[
			"name",
			"room_number",
			"room_type",
			"floor",
			"housekeeping_status",
			"service_status",
			"occupancy_status",
			"attendant",
		],
		order_by="floor asc, sort_order asc, room_number asc",
	)
	task_filters = {"property": property_name, "task_date": day, "status": ("!=", "Cancelled")}
	own_only = is_attendant_only()
	if own_only:
		task_filters["attendant_user"] = frappe.session.user
	tasks = frappe.get_all(
		"Housekeeping Task",
		filters=task_filters,
		fields=[
			"name",
			"room",
			"task_type",
			"status",
			"priority",
			"attendant",
			"guest_request",
			"started_on",
		],
		order_by="creation asc",
	)
	situations = room_situations(property_name, day)
	tasks_by_room = {}
	for task in tasks:
		tasks_by_room.setdefault(task.room, []).append(task)
	for room in rooms:
		situation = situations.get(room.name, {})
		room["situation"] = situation_text(situation)
		room["guest"] = situation.get("guest")
		room["departing"] = situation.get("departing", False)
		room["arriving"] = bool(situation.get("arrival"))
		room["vip"] = bool(situation.get("vip") or (situation.get("arrival") or {}).get("vip"))
		room["tasks"] = tasks_by_room.get(room.name, [])
	attendants = frappe.get_all(
		"Housekeeping Attendant",
		filters={"property": property_name, "is_active": 1},
		fields=["name", "on_duty", "color", "user"],
		order_by="attendant_name asc",
	)
	loads = {}
	for task in tasks:
		if task.attendant:
			loads.setdefault(task.attendant, {"tasks": 0, "done": 0})
			loads[task.attendant]["tasks"] += 1
			loads[task.attendant]["done"] += int(task.status in ("Done", "Inspected"))
	for attendant in attendants:
		attendant.update(loads.get(attendant.name, {"tasks": 0, "done": 0}))
	return {
		"business_date": day,
		"rooms": rooms,
		"attendants": attendants,
		"own_tasks_only": own_only,
		"inspection_required": cint(get_settings().inspection_required),
	}
