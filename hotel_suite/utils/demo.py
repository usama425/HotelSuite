"""Sample hotel for demos.

Creates rooms, rates, taxes, companies, guests and attendants, then plays three business days through the
real flows (bookings, check-ins, charges, housekeeping, payments, check-outs, a no-show and three night audits)
so the reports, room rack and folios have history. It ends on today's business date with arrivals,
departures, in-house guests and future bookings.
"""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from hotel_suite.utils import folios as folio_utils
from hotel_suite.utils import front_desk, housekeeping
from hotel_suite.utils.settings import default_property

ROOM_TYPES = [
	# name, code, beds, m², included guests, max adults, max children, max guests, rack, extra adult, extra child
	("Standard Queen", "STQ", "Queen", 22, 2, 2, 1, 3, 95, 25, 15),
	("Twin Room", "TWN", "Twin", 24, 2, 2, 1, 3, 105, 25, 15),
	("Deluxe King", "DLK", "King", 30, 2, 3, 2, 4, 140, 30, 20),
	("Family Room", "FAM", "King and Sofa Bed", 38, 2, 3, 3, 5, 180, 30, 20),
	("Junior Suite", "JRS", "King", 45, 2, 3, 1, 3, 230, 40, 25),
]
AMENITIES = {
	"Standard Queen": ["Wi-Fi", "Air Conditioning", "Flat-Screen TV", "Work Desk", "Hair Dryer"],
	"Twin Room": ["Wi-Fi", "Air Conditioning", "Flat-Screen TV", "Hair Dryer"],
	"Deluxe King": [
		"Wi-Fi",
		"Air Conditioning",
		"Flat-Screen TV",
		"Minibar",
		"In-Room Safe",
		"Coffee Machine",
		"Work Desk",
	],
	"Family Room": ["Wi-Fi", "Air Conditioning", "Flat-Screen TV", "Minibar", "Sofa Bed", "Kitchenette"],
	"Junior Suite": [
		"Wi-Fi",
		"Air Conditioning",
		"Flat-Screen TV",
		"Minibar",
		"In-Room Safe",
		"Coffee Machine",
		"Bathtub",
		"Balcony",
	],
}
DESCRIPTIONS = {
	"Standard Queen": "A bright, quiet room with a queen bed and a rain shower.",
	"Twin Room": "Two single beds, ideal for friends or colleagues travelling together.",
	"Deluxe King": "A spacious room with a king bed, a sitting corner and harbour views from the upper floors.",
	"Family Room": "A king bed and a sofa bed with space for the whole family.",
	"Junior Suite": "Our largest rooms: a separate lounge, a bathtub and a private balcony.",
}
FLOORS = [
	# floor, room type, first number, rooms, view
	(1, "Standard Queen", 101, 5, "Courtyard"),
	(1, "Twin Room", 106, 3, "Courtyard"),
	(2, "Deluxe King", 201, 5, "City"),
	(2, "Twin Room", 206, 3, "City"),
	(3, "Standard Queen", 301, 5, "City"),
	(3, "Deluxe King", 306, 3, "Sea"),
	(4, "Family Room", 401, 2, "Sea"),
	(4, "Junior Suite", 403, 4, "Sea"),
]
GUESTS = [
	# first, last, country, document, VIP
	("Emma", "Clarke", "United Kingdom", "Passport", "VIP"),
	("Lucas", "Meyer", "Germany", "Passport", ""),
	("Sofia", "Rossi", "Italy", "National ID", ""),
	("Kenji", "Watanabe", "Japan", "Passport", ""),
	("Aisha", "Rahman", "United Arab Emirates", "Passport", "VIP"),
	("Daniel", "Brooks", "United States", "Driving Licence", ""),
	("Chen", "Wei", "China", "Passport", ""),
	("Olivia", "Martin", "France", "National ID", ""),
	("Noah", "Wilson", "United States", "Passport", ""),
	("Hannah", "Schmidt", "Germany", "Passport", "VIP"),
	("Omar", "Haddad", "Jordan", "Passport", ""),
	("Isabella", "Garcia", "Spain", "National ID", ""),
	("Ethan", "Brown", "United Kingdom", "Passport", ""),
	("Grace", "Kim", "Canada", "Passport", ""),
	("Mateo", "Silva", "Brazil", "Passport", ""),
]
COMPANIES = [
	# name, type, rate plan, direct billing, commission
	("Atlas Consulting Group", "Corporate", "Corporate", 1, 0),
	("Bluewave Logistics", "Corporate", "Corporate", 0, 0),
	("Sunway Travel", "Travel Agent", None, 0, 10),
]
ATTENDANTS = [("Maria Lopez", "1, 2"), ("Ahmed Khan", "3"), ("Lina Novak", "4")]


def create_sample_hotel() -> dict:
	property_name = default_property()
	if not property_name:
		frappe.throw(_("Create a Hotel Property first."))
	if frappe.db.count("Room Reservation") or frappe.db.count("Guest Room", {"property": property_name}):
		frappe.throw(_("Sample data can only be loaded into a hotel without rooms or bookings."))
	frappe.flags.in_hotel_demo = True
	try:
		setup(property_name)
		guests = create_guests()
		stays = play_history(property_name, guests)
	finally:
		frappe.flags.in_hotel_demo = False
	return {
		"property": property_name,
		"rooms": frappe.db.count("Guest Room", {"property": property_name}),
		"reservations": len(stays),
		"night_audits": frappe.db.count("Night Audit", {"property": property_name, "docstatus": 1}),
	}


# ---------------------------------------------------------------- set-up
def setup(property_name: str):
	frappe.db.set_value(
		"Hotel Property",
		property_name,
		{
			"star_rating": "4",
			"phone": "+1 555 0100",
			"email": "stay@example.com",
			"address": "1 Harbour Road",
			"city": "Port Avalon",
			"invoice_header": "Harbour Hospitality Ltd. · Tax ID 00-1234567",
			"description": "<p>A friendly harbour-side hotel with 30 rooms, a restaurant and a rooftop bar.</p>",
		},
	)
	vat = _doc("Hotel Tax", "VAT", {"tax_name": "VAT", "rate": 10})
	levy = _doc("Hotel Tax", "Tourism Levy", {"tax_name": "Tourism Levy", "rate": 2})
	for code in frappe.get_all(
		"Charge Code", filters={"charge_group": ("not in", ("City Tax",))}, pluck="name"
	):
		if code == "CXL":
			continue
		charge = frappe.get_doc("Charge Code", code)
		if not charge.taxes:
			charge.append("taxes", {"tax": vat})
			if charge.charge_group == "Room":
				charge.append("taxes", {"tax": levy})
			charge.save()
	settings = frappe.get_single("HotelSuite Settings")
	settings.update(
		{
			"city_tax_amount": 2.5,
			"city_tax_basis": "Per Person per Night",
			"city_tax_charge_code": "CITY",
			"auto_assign_tasks": 1,
			"auto_no_show": 1,
		}
	)
	settings.save()
	for order, (
		name,
		code,
		beds,
		size,
		base,
		adults,
		children,
		guests,
		rack,
		extra_adult,
		extra_child,
	) in enumerate(ROOM_TYPES, start=1):
		_doc(
			"Room Type",
			name,
			{
				"room_type_name": name,
				"type_code": code,
				"bed_type": beds,
				"size_sqm": size,
				"base_occupancy": base,
				"max_adults": adults,
				"max_children": children,
				"max_occupancy": guests,
				"rack_rate": rack,
				"extra_adult_rate": extra_adult,
				"extra_child_rate": extra_child,
				"sort_order": order,
				"description": f"<p>{DESCRIPTIONS[name]}</p>",
				"amenities": [{"amenity": a} for a in AMENITIES[name] if frappe.db.exists("Room Amenity", a)],
			},
		)
	for floor, room_type, first, count, view in FLOORS:
		for number in range(first, first + count):
			_doc(
				"Guest Room",
				None,
				{
					"room_number": str(number),
					"property": property_name,
					"room_type": room_type,
					"floor": floor,
					"view": view,
					"accessible": int(number in (101, 201)),
				},
			)
	year = getdate(nowdate()).year
	plan = frappe.get_doc("Rate Plan", "Best Available Rate")
	if not plan.rates:
		for name, _code, *_rest in ROOM_TYPES:
			rack = frappe.db.get_value("Room Type", name, "rack_rate")
			plan.append("rates", {"room_type": name, "rate": rack, "weekend_rate": round(rack * 1.15)})
			plan.append(
				"rates",
				{
					"room_type": name,
					"from_date": f"{year}-12-20",
					"to_date": f"{year + 1}-01-03",
					"rate": round(rack * 1.3),
					"weekend_rate": round(rack * 1.4),
				},
			)
		plan.save()
	for name, account_type, rate_plan, direct, commission in COMPANIES:
		_doc(
			"Hotel Company",
			name,
			{
				"company_name": name,
				"account_type": account_type,
				"rate_plan": rate_plan,
				"allow_direct_billing": direct,
				"commission_percent": commission,
				"email": f"bookings@{name.split()[0].lower()}.example.com",
				"address": "Business Park, Port Avalon",
			},
		)
	for name, floors in ATTENDANTS:
		_doc(
			"Housekeeping Attendant",
			name,
			{"attendant_name": name, "property": property_name, "floors": floors, "on_duty": 1},
		)


def _doc(doctype: str, name: str | None, values: dict) -> str:
	if name and frappe.db.exists(doctype, name):
		return name
	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.insert()
	return doc.name


def create_guests() -> dict:
	guests = {}
	for index, (first, last, country_name, document, vip) in enumerate(GUESTS, start=1):
		country = country_name if frappe.db.exists("Country", country_name) else None
		guests[first] = _doc(
			"Hotel Guest",
			None,
			{
				"first_name": first,
				"last_name": last,
				"email": f"{first}.{last}@example.com".lower(),
				"phone": f"+1 555 01{index:02d}",
				"nationality": country,
				"country": country,
				"id_type": document,
				"id_number": f"X{4821000 + index * 137}",
				"vip": vip,
				"company": "Atlas Consulting Group" if first == "Emma" else None,
			},
		)
	return guests


# ---------------------------------------------------------------- history
def room(property_name: str, number) -> str:
	code = frappe.db.get_value("Hotel Property", property_name, "property_code")
	return f"{code}-{number}"


def book(
	property_name,
	guest,
	room_type,
	arrival,
	departure,
	number=None,
	rate_plan="Best Available Rate",
	**values,
):
	doc = frappe.new_doc("Room Reservation")
	doc.update(
		{
			"property": property_name,
			"guest": guest,
			"room_type": room_type,
			"arrival_date": getdate(arrival),
			"departure_date": getdate(departure),
			"room": room(property_name, number) if number else None,
			"rate_plan": rate_plan,
			"adults": values.pop("adults", 2),
			"children": values.pop("children", 0),
			"booking_channel": values.pop("channel", "Phone"),
			"status": values.pop("status", "Confirmed"),
			**values,
		}
	)
	doc.flags.skip_confirmation = True
	doc.insert()
	return doc.name


def charge(reservation: str, charge_code: str, amount=None, qty=1, description=None):
	stay = frappe.get_doc("Room Reservation", reservation)
	group = frappe.get_cached_value("Charge Code", charge_code, "charge_group")
	folio = folio_utils.routed_folio(stay, group)
	folio_utils.post_charge(folio, charge_code, amount, qty=qty, description=description)


def settle(reservation: str, method="Credit Card", reference="DEMO-4242"):
	front_desk.post_due_charges(reservation)
	for row in folio_utils.reservation_folios(reservation, "Open"):
		folio = frappe.get_doc("Guest Folio", row.name)
		if abs(folio.balance) >= 0.005:
			payment = "Direct Bill" if folio.bill_to == "Company" else method
			folio_utils.post_payment(folio, payment, folio.balance, reference=reference)


def check_out(reservation: str, method="Credit Card"):
	settle(reservation, method)
	front_desk.check_out(reservation)


def clean(property_name: str, number, inspect=True):
	"""Finish today's task for a room (or just mark it clean when it has none)."""
	name = room(property_name, number)
	tasks = frappe.get_all(
		"Housekeeping Task",
		filters={"room": name, "status": ("in", ("Pending", "In Progress"))},
		pluck="name",
	)
	for task in tasks:
		housekeeping.start_task(task)
		housekeeping.finish_task(task)
		if inspect:
			housekeeping.inspect_task(task, 1, _("Ready"))
	if not tasks:
		housekeeping.set_room_status(name, "Inspected")


def close_day(property_name: str):
	audit = frappe.new_doc("Night Audit")
	audit.property = property_name
	audit.insert()
	audit.submit()
	return audit.name


def play_history(property_name: str, guests: dict) -> list:
	today = getdate(nowdate())
	start = add_days(today, -3)
	frappe.db.set_value("Hotel Property", property_name, "current_business_date", start)
	stays = []

	# ---- day 1
	emma = book(
		property_name,
		guests["Emma"],
		"Deluxe King",
		start,
		add_days(today, 2),
		201,
		rate_plan="Corporate",
		company="Atlas Consulting Group",
		channel="Corporate",
		routing=[
			{"charge_group": "Room", "folio_window": "2", "bill_to": "Company"},
			{"charge_group": "City Tax", "folio_window": "2", "bill_to": "Company"},
		],
		special_requests="High floor, extra pillows",
	)
	lucas = book(property_name, guests["Lucas"], "Standard Queen", start, today, 101)
	sofia = book(
		property_name,
		guests["Sofia"],
		"Twin Room",
		start,
		add_days(start, 1),
		106,
		rate_plan="Bed and Breakfast",
		adults=1,
	)
	kenji = book(
		property_name,
		guests["Kenji"],
		"Standard Queen",
		add_days(start, 2),
		add_days(start, 4),
		channel="Online Travel Agency",
		adults=1,
	)
	olivia = book(
		property_name,
		guests["Olivia"],
		"Deluxe King",
		add_days(today, 5),
		add_days(today, 8),
		channel="Email",
	)
	stays += [emma, lucas, sofia, kenji, olivia]
	for name in (emma, lucas, sofia):
		front_desk.check_in(name)
	charge(emma, "FNB", 64.5, description="Dinner for two")
	charge(lucas, "BAR", 18, description="Cocktails")
	close_day(property_name)

	# ---- day 2
	clean(property_name, 101)
	check_out(sofia)
	clean(property_name, 106, inspect=False)
	aisha = book(
		property_name,
		guests["Aisha"],
		"Junior Suite",
		add_days(start, 1),
		add_days(today, 3),
		403,
		rate_plan="Bed and Breakfast",
		extras=[{"charge_code": "PARK", "frequency": "Every Night", "qty": 1}],
	)
	daniel = book(
		property_name,
		guests["Daniel"],
		"Standard Queen",
		add_days(start, 1),
		add_days(start, 2),
		102,
		channel="Walk-in",
		adults=1,
	)
	stays += [aisha, daniel]
	front_desk.check_in(aisha)
	front_desk.check_in(daniel)
	charge(aisha, "SPA", 85, description="Hot stone massage")
	charge(emma, "LNDRY", 22, description="Shirts pressed")
	close_day(property_name)

	# ---- day 3 (yesterday)
	check_out(daniel, "Cash")
	clean(property_name, 102, inspect=False)
	chen = book(
		property_name,
		guests["Chen"],
		"Family Room",
		add_days(start, 2),
		add_days(today, 1),
		401,
		rate_plan="Bed and Breakfast",
		children=2,
		channel="Hotel Website",
	)
	stays.append(chen)
	front_desk.check_in(chen)
	suite_task = frappe.get_all(
		"Housekeeping Task",
		filters={"room": room(property_name, 403), "status": "Pending"},
		pluck="name",
		limit=1,
	)
	if suite_task:
		task = frappe.get_doc("Housekeeping Task", suite_task[0])
		task.append("minibar", {"charge_code": "MB-WATER", "qty": 2})
		task.append("minibar", {"charge_code": "MB-SODA", "qty": 1})
		task.save()
		housekeeping.finish_task(task.name)
	front_desk.cancel(olivia, "Change of travel plans")
	charge(chen, "RMSVC", 38, description="Room service")
	close_day(property_name)

	# ---- today
	clean(property_name, 103)
	stays.append(
		book(
			property_name,
			guests["Noah"],
			"Standard Queen",
			today,
			add_days(today, 2),
			103,
			channel="Hotel Website",
		)
	)
	stays.append(
		book(
			property_name,
			guests["Hannah"],
			"Deluxe King",
			today,
			add_days(today, 4),
			rate_plan="Non-Refundable Saver",
			eta="15:30:00",
		)
	)
	stays.append(
		book(
			property_name,
			guests["Omar"],
			"Twin Room",
			today,
			add_days(today, 1),
			rate_plan="Corporate",
			company="Bluewave Logistics",
			channel="Corporate",
			adults=1,
		)
	)
	stays.append(
		book(
			property_name,
			guests["Mateo"],
			"Family Room",
			add_days(today, 2),
			add_days(today, 5),
			children=1,
			channel="Hotel Website",
		)
	)
	stays.append(
		book(
			property_name,
			guests["Isabella"],
			"Junior Suite",
			add_days(today, 3),
			add_days(today, 6),
			channel="Email",
		)
	)
	stays.append(
		book(
			property_name,
			guests["Ethan"],
			"Standard Queen",
			add_days(today, 7),
			add_days(today, 9),
			status="Tentative",
			adults=1,
		)
	)
	stays.append(
		book(
			property_name,
			guests["Grace"],
			"Deluxe King",
			add_days(today, 10),
			add_days(today, 12),
			channel="Travel Agent",
			company="Sunway Travel",
		)
	)
	frappe.get_doc(
		{
			"doctype": "Room Block",
			"room": room(property_name, 305),
			"block_type": "Out of Order",
			"from_date": today,
			"to_date": add_days(today, 2),
			"reason": "Maintenance",
			"description": "Air conditioning unit being replaced.",
		}
	).insert()
	frappe.get_doc(
		{
			"doctype": "Lost and Found Item",
			"property": property_name,
			"item_description": "Black umbrella",
			"category": "Other",
			"room": room(property_name, 106),
			"storage_location": "Housekeeping office, shelf B",
		}
	).insert()
	return stays
