"""Room rack (tape chart) and front desk data."""

import frappe
from frappe.utils import add_days, cint, flt, getdate

from hotel_suite.utils import availability
from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import business_date, get_settings

STAY_FIELDS = [
	"name",
	"guest_name",
	"room",
	"room_type",
	"arrival_date",
	"departure_date",
	"status",
	"adults",
	"children",
	"vip",
	"company",
	"booking_channel",
	"nights",
	"eta",
	"special_requests",
	"estimated_total",
]


def rack(property_name: str, start=None, days: int = 14) -> dict:
	today = business_date(property_name)
	start = getdate(start or add_days(today, -1))
	days = min(max(cint(days) or 14, 7), 62)
	end = add_days(start, days)
	order = {
		row.name: (cint(row.sort_order), row.name)
		for row in frappe.get_all("Room Type", fields=["name", "sort_order"])
	}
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
			"sort_order",
		],
	)
	rooms.sort(
		key=lambda r: (
			order.get(r.room_type, (0, r.room_type)),
			cint(r.sort_order),
			len(r.room_number),
			r.room_number,
		)
	)
	stays = frappe.get_all(
		"Room Reservation",
		filters={
			"property": property_name,
			"status": ("in", ("Tentative", "Confirmed", "Checked In", "Checked Out")),
			"arrival_date": ("<", end),
			"departure_date": (">", start),
		},
		fields=STAY_FIELDS,
		order_by="arrival_date asc",
	)
	blocks = frappe.db.sql(
		"""select b.name, b.room, b.from_date, b.to_date, b.block_type, b.reason
		from `tabRoom Block` b join `tabGuest Room` r on r.name = b.room
		where r.property = %s and b.status = 'Active' and b.from_date < %s and b.to_date >= %s""",
		(property_name, end, start),
		as_dict=True,
	)
	nights = calc.stay_nights(start, end)
	free = availability.availability(property_name, start, end)
	room_types = sorted({room.room_type for room in rooms}, key=lambda t: order.get(t, (0, t)))
	return {
		"start": start,
		"days": days,
		"dates": nights,
		"business_date": today,
		"room_types": [
			{
				"name": room_type,
				"rooms": free.get(room_type, {}).get("rooms", 0),
				"free": [free.get(room_type, {}).get("free", {}).get(night, 0) for night in nights],
			}
			for room_type in room_types
		],
		"rooms": rooms,
		"stays": [s for s in stays if s.room],
		"unassigned": [s for s in stays if not s.room and s.status in calc.ACTIVE_STATUSES],
		"blocks": blocks,
		"inspection_required": cint(get_settings().inspection_required),
	}


def front_desk(property_name: str) -> dict:
	"""Today's arrivals, in-house guests and departures with folio balances, plus the day's numbers."""
	today = business_date(property_name)
	arrivals = frappe.get_all(
		"Room Reservation",
		filters={
			"property": property_name,
			"status": ("in", ("Tentative", "Confirmed")),
			"arrival_date": ("<=", today),
		},
		fields=[*STAY_FIELDS, "deposit_required", "deposit_paid", "online_check_in"],
		order_by="eta asc, guest_name asc",
	)
	in_house = frappe.get_all(
		"Room Reservation",
		filters={"property": property_name, "status": "Checked In"},
		fields=STAY_FIELDS,
		order_by="departure_date asc, guest_name asc",
	)
	balances = {
		row.reservation: flt(row.balance)
		for row in frappe.db.sql(
			"""select f.reservation, sum(f.balance) as balance from `tabGuest Folio` f
			join `tabRoom Reservation` r on r.name = f.reservation
			where r.property = %s and r.status = 'Checked In' and f.status = 'Open' group by f.reservation""",
			property_name,
			as_dict=True,
		)
	}
	room_numbers = {
		row.name: row.room_number
		for row in frappe.get_all(
			"Guest Room",
			filters={"property": property_name},
			fields=["name", "room_number", "housekeeping_status", "occupancy_status"],
		)
	}
	room_state = {
		row.name: row
		for row in frappe.get_all(
			"Guest Room",
			filters={"property": property_name, "is_active": 1},
			fields=["name", "housekeeping_status", "occupancy_status", "service_status"],
		)
	}
	inspection = cint(get_settings().inspection_required)
	for stay in arrivals + in_house:
		stay["room_number"] = room_numbers.get(stay.room)
		stay["balance"] = balances.get(stay.name, 0.0)
		state = room_state.get(stay.room)
		stay["room_ready"] = bool(
			state
			and calc.room_ready(state.housekeeping_status, inspection)
			and state.occupancy_status == "Vacant"
		)
		stay["room_status"] = state.housekeeping_status if state else None
	departures = [s for s in in_house if getdate(s.departure_date) <= today]
	total = len(room_state)
	out_of_order = sum(1 for r in room_state.values() if r.service_status == "Out of Order")
	occupied = sum(1 for r in room_state.values() if r.occupancy_status == "Occupied")
	stats = calc.occupancy_stats(total, out_of_order, occupied, 0)
	return {
		"business_date": today,
		"arrivals": arrivals,
		"in_house": in_house,
		"departures": departures,
		"stats": {
			"rooms": total,
			"occupied": occupied,
			"out_of_order": out_of_order,
			"occupancy": stats["occupancy"],
			"vacant_ready": sum(
				1
				for r in room_state.values()
				if r.occupancy_status == "Vacant"
				and r.service_status != "Out of Order"
				and calc.room_ready(r.housekeeping_status, inspection)
			),
			"dirty": sum(1 for r in room_state.values() if r.housekeeping_status in ("Dirty", "Cleaning")),
			"arrivals": len(arrivals),
			"departures": len(departures),
		},
	}
