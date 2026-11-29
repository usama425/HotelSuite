"""Endpoints for the desk: reservation actions, folios, the room rack, the front desk page, the housekeeping
board and the night audit. Each one checks the user's permission on the document it changes."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, getdate

from hotel_suite.utils import availability, front_desk, housekeeping, night_audit, rack, rates
from hotel_suite.utils import folios as folio_utils
from hotel_suite.utils.permissions import require_roles
from hotel_suite.utils.settings import default_property

FRONT_OFFICE = ("Front Desk Agent", "Night Auditor")
HOUSEKEEPING = ("Housekeeping Supervisor", "Room Attendant")


def _property(property_name: str | None = None) -> str:
	name = property_name or default_property()
	if not name:
		frappe.throw(_("Create a Hotel Property first."), title=_("Setup Required"))
	return name


def _summary(doc) -> dict:
	return {
		"name": doc.name,
		"status": doc.status,
		"room": doc.room,
		"arrival_date": doc.arrival_date,
		"departure_date": doc.departure_date,
		"guest_name": doc.guest_name,
	}


# ---------------------------------------------------------------- reservations
@frappe.whitelist()
def quote(
	rate_plan: str,
	room_type: str,
	arrival_date: str,
	departure_date: str,
	adults: int = 2,
	children: int = 0,
	manual_rate=None,
	company: str | None = None,
):
	frappe.has_permission("Rate Plan", "read", throw=True)
	if getdate(departure_date) <= getdate(arrival_date):
		frappe.throw(_("The departure must be after the arrival."))
	result = rates.quote(
		rate_plan,
		room_type,
		arrival_date,
		departure_date,
		cint(adults),
		cint(children),
		flt(manual_rate) if manual_rate not in (None, "") else None,
	)
	result["problems"] = rates.plan_problems(rate_plan, arrival_date, departure_date, result, company=company)
	policy = frappe.get_cached_value("Rate Plan", rate_plan, "cancellation_policy")
	result["policy"] = rates.policy_summary(rates.policy_dict(policy))
	return result


@frappe.whitelist()
def room_type_availability(
	property: str, arrival_date: str, departure_date: str, reservation: str | None = None
):
	frappe.has_permission("Room Reservation", "read", throw=True)
	if getdate(departure_date) <= getdate(arrival_date):
		return []
	data = availability.availability(property, arrival_date, departure_date, reservation)
	return [
		{"room_type": room_type, "rooms": values["rooms"], "free": min(values["free"].values() or [0])}
		for room_type, values in sorted(data.items())
	]


@frappe.whitelist()
def free_rooms(
	property: str,
	arrival_date: str,
	departure_date: str,
	room_type: str | None = None,
	reservation: str | None = None,
):
	frappe.has_permission("Room Reservation", "read", throw=True)
	return availability.free_rooms(property, arrival_date, departure_date, room_type or None, reservation)


@frappe.whitelist()
def confirm_reservation(reservation: str):
	return _summary(front_desk.confirm(reservation))


@frappe.whitelist()
def assign_room(reservation: str, room: str | None = None, reason: str | None = None):
	return _summary(front_desk.assign_room(reservation, room, reason))


@frappe.whitelist()
def check_in(
	reservation: str, room: str | None = None, guest_details=None, upgrade_reason: str | None = None
):
	details = frappe.parse_json(guest_details) if guest_details else None
	return _summary(front_desk.check_in(reservation, room, details, upgrade_reason))


@frappe.whitelist()
def check_out_summary(reservation: str):
	"""What stands between the guest and check-out (posts the nights still due first)."""
	result = front_desk.post_due_charges(reservation)
	result["payment_methods"] = frappe.get_all(
		"Hotel Payment Method",
		filters={"is_active": 1},
		fields=["name", "payment_type", "requires_reference"],
		order_by="sort_order asc",
	)
	return result


@frappe.whitelist()
def check_out(reservation: str):
	return front_desk.check_out(reservation)


@frappe.whitelist()
def cancellation_quote(reservation: str):
	return front_desk.cancellation_quote(reservation)


@frappe.whitelist()
def cancel_reservation(reservation: str, reason: str, waive_fee: int = 0):
	return front_desk.cancel(reservation, reason, cint(waive_fee))


@frappe.whitelist()
def mark_no_show(reservation: str, waive_fee: int = 0):
	return front_desk.mark_no_show(reservation, cint(waive_fee))


@frappe.whitelist()
def move_room(reservation: str, room: str, reason: str, charge_new_type: int = 0):
	return _summary(front_desk.move_room(reservation, room, reason, cint(charge_new_type)))


@frappe.whitelist()
def get_calendar_events(start: str, end: str, filters=None):
	"""Bookings for the calendar view (all-day events from arrival to departure)."""
	frappe.has_permission("Room Reservation", "read", throw=True)
	doctype = "Room Reservation"
	conditions = [
		[doctype, "arrival_date", "<", getdate(end)],
		[doctype, "departure_date", ">", getdate(start)],
		[doctype, "status", "not in", ["Cancelled", "No Show"]],
	]
	extra = frappe.parse_json(filters) if filters else []
	if isinstance(extra, dict):
		conditions += [[doctype, field, "=", value] for field, value in extra.items()]
	else:
		for row in extra or []:
			if isinstance(row, list | tuple) and len(row) >= 3:
				conditions.append(list(row[:4]) if len(row) >= 4 else [doctype, *row[:3]])
	stays = frappe.get_list(
		doctype,
		filters=conditions,
		fields=["name", "guest_name", "room", "arrival_date", "departure_date", "status", "color"],
		limit_page_length=1000,
	)
	numbers = {r.name: r.room_number for r in frappe.get_all("Guest Room", fields=["name", "room_number"])}
	return [
		{
			"name": s.name,
			"start": s.arrival_date,
			"end": s.departure_date,
			"title": "{} {}".format(numbers.get(s.room, "-"), s.guest_name),
			"allDay": 1,
			"convertToUserTz": 0,
			"color": s.color,
		}
		for s in stays
	]


@frappe.whitelist()
def calendar_update(args, field_map=None):
	"""Dragging or stretching a booking on the calendar view changes its dates."""
	args = frappe.parse_json(args)
	doc = front_desk.get_reservation(args.get("name"))
	arrival = getdate(args.get("start"))
	departure = None
	if args.get("end"):
		# multi-day events end at midnight of the departure day; one-day events at 23:59:59 the day before
		end = get_datetime(args.get("end"))
		departure = (
			getdate(end) if (end.hour, end.minute, end.second) == (0, 0, 0) else add_days(getdate(end), 1)
		)
	if doc.status == "Checked In":
		if arrival != getdate(doc.arrival_date):
			frappe.throw(
				_("In-house guests keep their arrival date; stretch the booking to change the departure.")
			)
	elif doc.status not in ("Tentative", "Confirmed"):
		frappe.throw(_("{0} bookings cannot be moved.").format(_(doc.status)))
	else:
		nights = (getdate(doc.departure_date) - getdate(doc.arrival_date)).days
		doc.arrival_date = arrival
		departure = departure or add_days(arrival, nights)
	if departure:
		doc.departure_date = departure
	doc.save()
	return _summary(doc)


# ---------------------------------------------------------------- folios
def _folio(name: str, ptype: str = "write"):
	doc = frappe.get_doc("Guest Folio", name)
	doc.check_permission(ptype)
	return doc


def _folio_state(doc) -> dict:
	return {"name": doc.name, "balance": doc.balance, "status": doc.status}


@frappe.whitelist()
def reservation_folios(reservation: str):
	frappe.get_doc("Room Reservation", reservation).check_permission("read")
	return folio_utils.reservation_folios(reservation)


@frappe.whitelist()
def post_charge(
	folio: str,
	charge_code: str,
	qty=1,
	rate=None,
	amount=None,
	description: str | None = None,
	reference: str | None = None,
):
	doc = _folio(folio)
	code = frappe.get_cached_doc("Charge Code", charge_code)
	if not cint(code.allow_manual_posting):
		require_roles("Night Auditor", action=_("post {0} by hand").format(code.charge_name))
	if amount not in (None, "") and flt(amount) < 0:
		require_roles("Night Auditor", action=_("post negative charges"))
	folio_utils.post_charge(
		doc,
		charge_code,
		None if amount in (None, "") else flt(amount),
		qty=flt(qty) or 1,
		rate=None if rate in (None, "") else flt(rate),
		description=description,
		reference=reference,
	)
	return _folio_state(doc)


@frappe.whitelist()
def add_payment(
	folio: str, payment_method: str, amount, reference: str | None = None, description: str | None = None
):
	doc = _folio(folio)
	folio_utils.post_payment(doc, payment_method, flt(amount), reference=reference, description=description)
	return _folio_state(doc)


@frappe.whitelist()
def void_transaction(folio: str, row: str, reason: str):
	doc = _folio(folio)
	folio_utils.void_transaction(doc, row, reason)
	return _folio_state(doc)


@frappe.whitelist()
def post_correction(folio: str, row: str, amount, reason: str):
	doc = _folio(folio)
	folio_utils.post_correction(doc, row, flt(amount), reason)
	return _folio_state(doc)


@frappe.whitelist()
def transfer_transactions(folio: str, rows, target_folio: str):
	doc = _folio(folio)
	target = _folio(target_folio)
	count = folio_utils.transfer_transactions(doc, frappe.parse_json(rows) or [], target)
	return {"moved": count, **_folio_state(doc)}


@frappe.whitelist()
def split_transaction(folio: str, row: str, mode: str, value, target_folio: str | None = None):
	doc = _folio(folio)
	target = _folio(target_folio) if target_folio and target_folio != folio else None
	folio_utils.split_transaction(doc, row, mode, flt(value), target)
	return _folio_state(doc)


@frappe.whitelist()
def target_folios(folio: str):
	"""Open folios the lines of a folio can be transferred or split to (same property)."""
	doc = _folio(folio, "read")
	return frappe.db.sql(
		"""select f.name, f.folio_window, f.bill_to_name, f.balance, r.guest_name, r.room, g.room_number
		from `tabGuest Folio` f
		join `tabRoom Reservation` r on r.name = f.reservation
		left join `tabGuest Room` g on g.name = r.room
		where f.property = %s and f.status = 'Open' and f.name != %s
			and (f.reservation = %s or r.status = 'Checked In')
		order by f.reservation = %s desc, g.room_number, f.folio_window""",
		(doc.property, doc.name, doc.reservation, doc.reservation),
		as_dict=True,
	)


@frappe.whitelist()
def new_folio(reservation: str, bill_to: str = "Guest", company: str | None = None):
	doc = front_desk.get_reservation(reservation)
	frappe.has_permission("Guest Folio", "create", throw=True)
	return folio_utils.create_folio(doc, None, bill_to, company).name


@frappe.whitelist()
def close_folio(folio: str):
	doc = _folio(folio)
	folio_utils.close_folio(doc)
	return _folio_state(doc)


@frappe.whitelist()
def reopen_folio(folio: str, reason: str):
	doc = _folio(folio)
	folio_utils.reopen_folio(doc, reason)
	return _folio_state(doc)


# ---------------------------------------------------------------- room rack and front desk
@frappe.whitelist()
def get_room_rack(property: str | None = None, start: str | None = None, days: int = 14):
	frappe.has_permission("Room Reservation", "read", throw=True)
	return rack.rack(_property(property), start, cint(days))


@frappe.whitelist()
def rack_move(reservation: str, room: str, arrival_date: str | None = None, reason: str | None = None):
	return _summary(front_desk.rack_move(reservation, room, arrival_date, reason))


@frappe.whitelist()
def get_front_desk(property: str | None = None):
	frappe.has_permission("Room Reservation", "read", throw=True)
	return rack.front_desk(_property(property))


@frappe.whitelist()
def properties():
	return frappe.get_all(
		"Hotel Property", filters={"is_active": 1}, pluck="name", order_by="property_name asc"
	)


# ---------------------------------------------------------------- housekeeping
@frappe.whitelist()
def get_housekeeping_board(property: str | None = None):
	require_roles(*HOUSEKEEPING, *FRONT_OFFICE, action=_("open the housekeeping board"))
	return housekeeping.board(_property(property))


@frappe.whitelist()
def set_room_status(room: str, status: str):
	housekeeping.change_room_status(room, status)
	return status


@frappe.whitelist()
def start_task(task: str):
	return housekeeping.start_task(task).status


@frappe.whitelist()
def finish_task(task: str):
	return housekeeping.finish_task(task).status


@frappe.whitelist()
def inspect_task(task: str, passed: int, notes: str | None = None):
	return housekeeping.inspect_task(task, cint(passed), notes).status


@frappe.whitelist()
def assign_task(task: str, attendant: str | None = None):
	return housekeeping.assign_task(task, attendant).attendant


@frappe.whitelist()
def generate_housekeeping_tasks(property: str | None = None):
	require_roles("Housekeeping Supervisor", action=_("plan housekeeping"))
	return housekeeping.generate_tasks(_property(property))


@frappe.whitelist()
def assign_housekeeping_tasks(property: str | None = None):
	require_roles("Housekeeping Supervisor", action=_("assign rooms"))
	return housekeeping.assign_tasks(_property(property))


@frappe.whitelist()
def return_room_to_service(block: str, resolution: str | None = None):
	doc = frappe.get_doc("Room Block", block)
	doc.check_permission("write")
	return doc.return_to_service(resolution).status


# ---------------------------------------------------------------- night audit and setup
@frappe.whitelist()
def night_audit_preview(property: str | None = None):
	require_roles(*FRONT_OFFICE, action=_("run the night audit checks"))
	return night_audit.preview(_property(property))


@frappe.whitelist()
def make_journal_entry(night_audit_name: str):
	from hotel_suite.utils.accounting import make_night_audit_journal_entry

	doc = frappe.get_doc("Night Audit", night_audit_name)
	doc.check_permission("read")
	require_roles(action=_("book night audits in accounts"))
	return make_night_audit_journal_entry(doc)


@frappe.whitelist()
def load_sample_data():
	require_roles(action=_("load sample data"))
	from hotel_suite.utils.demo import create_sample_hotel

	return create_sample_hotel()
