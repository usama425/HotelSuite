"""Room inventory: what is free by room type and by room.

A stay occupies the nights [arrival, departure). A room block (out of order) covers its nights from..to, both
included. Bookings with a room count against that room's type (an upgrade uses the bigger room); bookings
without a room count against the type that was booked.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate

from hotel_suite.utils import calculations as calc

ACTIVE = calc.ACTIVE_STATUSES


def rooms_by_type(property_name: str) -> dict:
	return {
		row.room_type: row.rooms
		for row in frappe.db.sql(
			"""select room_type, count(*) as rooms from `tabGuest Room`
			where property = %s and is_active = 1 group by room_type""",
			property_name,
			as_dict=True,
		)
	}


def out_of_order_by_type(property_name: str, start, end) -> dict:
	"""{room type: {night: rooms out of order}} for the nights [start, end)."""
	start, end = getdate(start), getdate(end)
	blocks = frappe.db.sql(
		"""select b.room, b.from_date, b.to_date, r.room_type
		from `tabRoom Block` b join `tabGuest Room` r on r.name = b.room
		where r.property = %s and r.is_active = 1 and b.status = 'Active' and b.block_type = 'Out of Order'
			and b.from_date < %s and b.to_date >= %s""",
		(property_name, end, start),
		as_dict=True,
	)
	seen = set()
	result = defaultdict(lambda: defaultdict(int))
	for block in blocks:
		night = max(getdate(block.from_date), start)
		last = min(getdate(block.to_date), add_days(end, -1))
		while night <= last:
			if (block.room, night) not in seen:
				seen.add((block.room, night))
				result[block.room_type][night] += 1
			night = add_days(night, 1)
	return result


def booked_by_type(property_name: str, start, end, exclude: str | None = None) -> dict:
	"""{room type: {night: bookings}} for the nights [start, end)."""
	start, end = getdate(start), getdate(end)
	bookings = frappe.db.sql(
		"""select name, room_type, inventory_room_type, arrival_date, departure_date
		from `tabRoom Reservation`
		where property = %s and status in %s and arrival_date < %s and departure_date > %s and name != %s""",
		(property_name, ACTIVE, end, start, exclude or ""),
		as_dict=True,
	)
	result = defaultdict(lambda: defaultdict(int))
	for booking in bookings:
		room_type = booking.inventory_room_type or booking.room_type
		night = max(getdate(booking.arrival_date), start)
		last = min(getdate(booking.departure_date), end)
		while night < last:
			result[room_type][night] += 1
			night = add_days(night, 1)
	return result


def availability(property_name: str, start, end, exclude: str | None = None) -> dict:
	"""{room type: {"rooms": n, "free": {night: free rooms}}} for the nights [start, end)."""
	nights = calc.stay_nights(start, end)
	rooms = rooms_by_type(property_name)
	ooo = out_of_order_by_type(property_name, start, end)
	booked = booked_by_type(property_name, start, end, exclude)
	return {
		room_type: {
			"rooms": count,
			"free": calc.free_by_night(nights, count, ooo.get(room_type), booked.get(room_type)),
		}
		for room_type, count in rooms.items()
	}


def free_by_night(property_name: str, room_type: str, arrival, departure, exclude: str | None = None) -> dict:
	nights = calc.stay_nights(arrival, departure)
	count = rooms_by_type(property_name).get(room_type, 0)
	ooo = out_of_order_by_type(property_name, arrival, departure).get(room_type)
	booked = booked_by_type(property_name, arrival, departure, exclude).get(room_type)
	return calc.free_by_night(nights, count, ooo, booked)


def lock_room_type(room_type: str):
	"""Serialise bookings of one room type until the transaction ends (no two last rooms sold at once)."""
	frappe.db.sql("select name from `tabRoom Type` where name = %s for update", room_type)


def check_room_type_available(
	property_name: str, room_type: str, arrival, departure, exclude: str | None = None, overbooking: int = 0
):
	lock_room_type(room_type)
	free = free_by_night(property_name, room_type, arrival, departure, exclude)
	if not calc.sellable(free, overbooking):
		full = [night for night, value in free.items() if value + cint(overbooking) < 1]
		frappe.throw(
			_("No {0} room is left on {1}.").format(
				frappe.bold(room_type), ", ".join(frappe.format_value(n, {"fieldtype": "Date"}) for n in full)
			),
			title=_("Fully Booked"),
		)


def room_conflicts(room: str, arrival, departure, exclude: str | None = None) -> list:
	return frappe.db.sql(
		"""select name, guest_name, arrival_date, departure_date, status from `tabRoom Reservation`
		where room = %s and status in %s and arrival_date < %s and departure_date > %s and name != %s
		order by arrival_date""",
		(room, ACTIVE, getdate(departure), getdate(arrival), exclude or ""),
		as_dict=True,
	)


def room_blocks(room: str, arrival, departure, exclude: str | None = None, block_type="Out of Order") -> list:
	return frappe.db.sql(
		"""select name, from_date, to_date, block_type from `tabRoom Block`
		where room = %s and status = 'Active' and block_type = %s and from_date < %s and to_date >= %s
			and name != %s order by from_date""",
		(room, block_type, getdate(departure), getdate(arrival), exclude or ""),
		as_dict=True,
	)


def busy_rooms(property_name: str, arrival, departure, exclude: str | None = None) -> set:
	"""Rooms booked or out of order on any night of [arrival, departure)."""
	reserved = frappe.db.sql_list(
		"""select room from `tabRoom Reservation`
		where property = %s and status in %s and ifnull(room, '') != ''
			and arrival_date < %s and departure_date > %s and name != %s""",
		(property_name, ACTIVE, getdate(departure), getdate(arrival), exclude or ""),
	)
	blocked = frappe.db.sql_list(
		"""select b.room from `tabRoom Block` b join `tabGuest Room` r on r.name = b.room
		where r.property = %s and b.status = 'Active' and b.block_type = 'Out of Order'
			and b.from_date < %s and b.to_date >= %s""",
		(property_name, getdate(departure), getdate(arrival)),
	)
	return set(reserved) | set(blocked)


def free_rooms(
	property_name: str, arrival, departure, room_type: str | None = None, exclude: str | None = None
) -> list[dict]:
	"""Rooms free for a stay: rooms in service and ready first, then by floor and number."""
	from hotel_suite.utils.settings import get_settings

	busy = busy_rooms(property_name, arrival, departure, exclude)
	filters = {"property": property_name, "is_active": 1}
	if room_type:
		filters["room_type"] = room_type
	rooms = frappe.get_all(
		"Guest Room",
		filters=filters,
		fields=[
			"name",
			"room_number",
			"room_type",
			"floor",
			"housekeeping_status",
			"service_status",
			"occupancy_status",
			"sort_order",
		],
	)
	inspection = cint(get_settings().inspection_required)
	free = []
	for room in rooms:
		if room.name in busy:
			continue
		room["ready"] = (
			calc.room_ready(room.housekeeping_status, inspection) and room.occupancy_status == "Vacant"
		)
		free.append(room)
	free.sort(
		key=lambda r: (
			r.service_status != "In Service",
			not r["ready"],
			cint(r.floor),
			cint(r.sort_order),
			len(r.room_number or ""),
			r.room_number or "",
		)
	)
	return free
