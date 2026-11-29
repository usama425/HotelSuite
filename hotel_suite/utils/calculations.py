"""Hotel maths.

Pure Python (no Frappe imports), so every rule can be unit tested without a site: nights and date overlaps,
nightly prices from rate plan seasons with weekend and extra-guest prices, package inclusions, inclusive or
exclusive taxes, cancellation, no-show and deposit rules, folio balances and charge splitting, folio routing,
room-type availability, the night audit's occupancy statistics and when an audit may run, and how housekeeping
tasks are planned and shared between attendants.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

RESERVATION_FLOW = {
	"Tentative": ("Confirmed", "Checked In", "Cancelled"),
	"Confirmed": ("Checked In", "Cancelled", "No Show"),
	"Checked In": ("Checked Out",),
	"Checked Out": (),
	"Cancelled": (),
	"No Show": (),
}

# Bookings that hold a room (and count against availability)
ACTIVE_STATUSES = ("Tentative", "Confirmed", "Checked In")

HOUSEKEEPING_FLOW = {
	"Pending": ("In Progress", "Done", "Cancelled"),
	"In Progress": ("Pending", "Done", "Cancelled"),
	"Done": ("Inspected", "Pending"),
	"Inspected": (),
	"Cancelled": ("Pending",),
}

FEE_RULES = ("First Night", "Percent of Stay", "Full Stay", "Fixed Amount", "No Charge")


# ---------------------------------------------------------------- basics
def money(value, precision: int = 2) -> float:
	"""Round half up (not banker's rounding), as on an invoice."""
	quantum = Decimal(1).scaleb(-precision)
	return float(Decimal(str(value or 0)).quantize(quantum, rounding=ROUND_HALF_UP))


def pct(part, whole) -> float:
	return float(part or 0) / float(whole) * 100 if whole else 0.0


def can_transition(flow: dict, current: str, new: str) -> bool:
	return current == new or new in flow.get(current, ())


# ---------------------------------------------------------------- dates
def to_date(value) -> date:
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def to_time(value) -> time:
	"""A time from a time, datetime, 'HH:MM[:SS]' string or the timedelta MariaDB returns for TIME columns."""
	if value is None or value == "":
		return time(0, 0)
	if isinstance(value, time):
		return value
	if isinstance(value, datetime):
		return value.time()
	if isinstance(value, timedelta):
		seconds = int(value.total_seconds()) % 86400
		return time(seconds // 3600, seconds % 3600 // 60, seconds % 60)
	parts = str(value).split(".")[0].split(":")
	h, m, s = (int(parts[i]) if len(parts) > i and parts[i] else 0 for i in range(3))
	return time(h % 24, m, s)


def stay_nights(arrival, departure) -> list[date]:
	"""The nights of a stay: arrival 10th, departure 13th = nights of the 10th, 11th and 12th."""
	start, end = to_date(arrival), to_date(departure)
	return [start + timedelta(days=i) for i in range((end - start).days)]


def overlaps(start_a, end_a, start_b, end_b) -> bool:
	"""Half-open ranges [start, end): a stay leaving on the 5th does not overlap one arriving on the 5th."""
	return to_date(start_a) < to_date(end_b) and to_date(start_b) < to_date(end_a)


def block_overlaps(block_from, block_to, arrival, departure) -> bool:
	"""A room block covers the nights from `block_from` to `block_to`, both included."""
	return overlaps(block_from, to_date(block_to) + timedelta(days=1), arrival, departure)


def is_weekend(night, weekend_days: Iterable[str] = ()) -> bool:
	return WEEKDAYS[to_date(night).weekday()] in set(weekend_days or ())


def check_in_datetime(arrival, check_in_time) -> datetime:
	return datetime.combine(to_date(arrival), to_time(check_in_time))


def lead_days(booked_on, arrival) -> int:
	return max((to_date(arrival) - to_date(booked_on)).days, 0)


# ---------------------------------------------------------------- rates
def pick_rate_row(rows: Iterable[dict], room_type: str, night) -> dict | None:
	"""The rate row of a room type for a night.

	Dated rows beat open-ended ones and shorter seasons beat longer ones, so a 'Christmas' row inside a 'Winter'
	row wins; among equally specific rows the last one wins.
	"""
	night = to_date(night)
	best, best_key = None, None
	for index, row in enumerate(rows or ()):
		if row.get("room_type") != room_type:
			continue
		start = to_date(row["from_date"]) if row.get("from_date") else None
		end = to_date(row["to_date"]) if row.get("to_date") else None
		if (start and night < start) or (end and night > end):
			continue
		if start and end:
			span = (end - start).days
		elif start or end:
			span = 10**6
		else:
			span = 10**7
		key = (span, -index)
		if best_key is None or key < best_key:
			best, best_key = row, key
	return best


def combine_adjustments(adjustments: Iterable) -> float:
	"""One percentage for a chain of derived rate plans: -10% of a plan that is itself +20% = +8%."""
	factor = 1.0
	for adjustment in adjustments or ():
		factor *= 1 + float(adjustment or 0) / 100
	return (factor - 1) * 100


def night_price(
	night,
	room_type: str,
	adults: int,
	children: int = 0,
	*,
	rows: Iterable[dict] = (),
	weekend_days: Iterable[str] = (),
	base_occupancy: int = 2,
	rack_rate=0,
	extra_adult_rate=0,
	extra_child_rate=0,
	adjustment=0.0,
) -> dict:
	"""Price of one night.

	The rate covers `base_occupancy` guests. Extra adults pay the extra-adult price; children first fill the
	places the rate already covers, then pay the child price. Without a rate row the room type's rack rate is
	used. A row marked closed (stop sell) makes the night unsellable.
	"""
	row = pick_rate_row(rows, room_type, night)
	if row and row.get("stop_sell"):
		return {
			"night": to_date(night),
			"rate": None,
			"closed": True,
			"min_stay": int(row.get("min_stay") or 0),
		}
	weekend = is_weekend(night, weekend_days)
	if row:
		base = (
			float(row.get("weekend_rate") or 0)
			if weekend and row.get("weekend_rate")
			else float(row.get("rate") or 0)
		)
		extra_adult = float(row.get("extra_adult") or 0) or float(extra_adult_rate or 0)
		extra_child = float(row.get("extra_child") or 0) or float(extra_child_rate or 0)
		min_stay = int(row.get("min_stay") or 0)
	else:
		base, extra_adult, extra_child, min_stay = (
			float(rack_rate or 0),
			float(extra_adult_rate or 0),
			float(extra_child_rate or 0),
			0,
		)
	included = max(int(base_occupancy or 0), 1)
	adults, children = max(int(adults or 0), 0), max(int(children or 0), 0)
	extra_adults = max(adults - included, 0)
	extra_children = max(children - max(included - adults, 0), 0)
	rate = (base + extra_adults * extra_adult + extra_children * extra_child) * (
		1 + float(adjustment or 0) / 100
	)
	return {
		"night": to_date(night),
		"rate": money(max(rate, 0)),
		"closed": False,
		"min_stay": min_stay,
		"weekend": weekend,
	}


def inclusion_total(inclusion: dict, adults: int, children: int = 0) -> float:
	"""Nightly amount of a package (breakfast...) charged per adult, per person or per room."""
	amount = float(inclusion.get("amount") or 0)
	adults, children = max(int(adults or 0), 0), max(int(children or 0), 0)
	basis = inclusion.get("basis") or "Per Room"
	if basis == "Per Adult":
		return money(amount * adults)
	if basis == "Per Person":
		return money(amount * (adults + children))
	return money(amount)


def split_night(rate, inclusions: Iterable[dict], adults: int, children: int = 0) -> dict:
	"""How one night is posted: included packages are taken out of the room revenue and posted under their own
	charge; packages that are not included are charged on top of the rate."""
	packages, included, extra = [], 0.0, 0.0
	for inclusion in inclusions or ():
		amount = inclusion_total(inclusion, adults, children)
		if not amount:
			continue
		is_included = bool(inclusion.get("included_in_rate"))
		packages.append(
			{"charge_code": inclusion.get("charge_code"), "amount": amount, "included": is_included}
		)
		if is_included:
			included += amount
		else:
			extra += amount
	room = money(float(rate or 0) - included)
	return {
		"room": room,
		"packages": packages,
		"included": money(included),
		"extra": money(extra),
		"guest_pays": money(float(rate or 0) + extra),
		"valid": room >= 0,
	}


def quote_stay(arrival, departure, room_type: str, adults: int, children: int = 0, **pricing) -> dict:
	"""Every night of a stay priced, with totals. `pricing` goes to night_price; `inclusions` adds the packages
	that are charged on top of the rate to the total. The minimum stay is the arrival night's."""
	inclusions = pricing.pop("inclusions", ())
	nights = [night_price(n, room_type, adults, children, **pricing) for n in stay_nights(arrival, departure)]
	open_nights = [n for n in nights if not n["closed"]]
	room_total = money(sum(n["rate"] for n in open_nights))
	packages = money(sum(split_night(n["rate"], inclusions, adults, children)["extra"] for n in open_nights))
	count = len(nights)
	return {
		"nights": nights,
		"count": count,
		"room_total": room_total,
		"package_total": packages,
		"total": money(room_total + packages),
		"average": money(room_total / count) if count else 0.0,
		"closed": [n["night"] for n in nights if n["closed"]],
		"min_stay": nights[0]["min_stay"] if nights else 0,
	}


# ---------------------------------------------------------------- taxes
def split_tax(amount, rates: Iterable[tuple[str, float]] = (), inclusive: bool = True) -> dict:
	"""Net, taxes and gross of an amount. `rates` = [(tax, percent)].

	Inclusive amounts already contain the taxes; the last tax absorbs the rounding so that net plus taxes is
	always exactly the gross. Negative amounts (rebates) split the same way.
	"""
	rates = [(name, float(rate or 0)) for name, rate in rates or () if float(rate or 0)]
	total_rate = sum(rate for _name, rate in rates)
	value = money(amount)
	if inclusive:
		gross = value
		net = money(gross * 100 / (100 + total_rate)) if total_rate else gross
	else:
		net = value
	taxes = [{"tax": name, "rate": rate, "amount": money(net * rate / 100)} for name, rate in rates]
	if inclusive:
		difference = money(gross - net - sum(t["amount"] for t in taxes))
		if taxes and difference:
			taxes[-1]["amount"] = money(taxes[-1]["amount"] + difference)
	else:
		gross = money(net + sum(t["amount"] for t in taxes))
	return {"net": net, "tax": money(gross - net), "gross": gross, "taxes": taxes}


def city_tax(amount, basis: str, adults: int, children: int = 0) -> float:
	"""City / tourism tax for one night."""
	amount = float(amount or 0)
	adults, children = max(int(adults or 0), 0), max(int(children or 0), 0)
	if not amount:
		return 0.0
	if basis == "Per Room per Night":
		return money(amount)
	if basis == "Per Adult per Night":
		return money(amount * adults)
	return money(amount * (adults + children))


# ---------------------------------------------------------------- policies
def rule_amount(rule: str | None, value, night_rates: Iterable) -> float:
	"""Amount of a fee or deposit rule over the nightly rates of a stay."""
	rates = [float(r or 0) for r in night_rates or ()]
	total = sum(rates)
	if not rates or rule in (None, "", "No Charge", "No Deposit"):
		return 0.0
	if rule == "First Night":
		return money(rates[0])
	if rule == "Percent of Stay":
		return money(total * min(max(float(value or 0), 0), 100) / 100)
	if rule == "Full Stay":
		return money(total)
	if rule == "Fixed Amount":
		return money(min(max(float(value or 0), 0), total))
	return 0.0


def free_cancellation_until(policy: dict, arrival, check_in_time) -> datetime | None:
	"""Last moment to cancel for free (None for non-refundable bookings)."""
	if not policy or policy.get("non_refundable"):
		return None
	hours = int(policy.get("free_cancellation_hours") or 0)
	return check_in_datetime(arrival, check_in_time) - timedelta(hours=hours)


def cancellation_fee(policy: dict, arrival, check_in_time, cancelled_at: datetime, night_rates) -> float:
	if not policy:
		return 0.0
	if policy.get("non_refundable"):
		return rule_amount("Full Stay", 0, night_rates)
	deadline = free_cancellation_until(policy, arrival, check_in_time)
	if deadline and cancelled_at <= deadline:
		return 0.0
	return rule_amount(
		policy.get("late_cancellation_fee"), policy.get("late_cancellation_value"), night_rates
	)


def no_show_fee(policy: dict, night_rates) -> float:
	if not policy:
		return 0.0
	if policy.get("non_refundable"):
		return rule_amount("Full Stay", 0, night_rates)
	return rule_amount(policy.get("no_show_fee"), policy.get("no_show_value"), night_rates)


def deposit_terms(policy: dict, night_rates, booked_on, arrival) -> dict:
	"""Deposit amount and due date (never after arrival)."""
	if not policy:
		return {"amount": 0.0, "due_date": None}
	amount = rule_amount(policy.get("deposit_rule"), policy.get("deposit_value"), night_rates)
	due = None
	if amount:
		due = min(
			to_date(booked_on) + timedelta(days=int(policy.get("deposit_due_days") or 0)), to_date(arrival)
		)
	return {"amount": amount, "due_date": due}


# ---------------------------------------------------------------- folios
def folio_totals(rows: Iterable[dict]) -> dict:
	"""Charges (tax included), the tax in them, payments and the balance still owed. Void rows do not count."""
	charges = tax = payments = 0.0
	for row in rows or ():
		if row.get("is_void"):
			continue
		if row.get("entry_type") == "Payment":
			payments += float(row.get("amount") or 0)
		else:
			charges += float(row.get("amount") or 0)
			tax += float(row.get("tax_amount") or 0)
	return {
		"charges": money(charges),
		"tax": money(tax),
		"payments": money(payments),
		"balance": money(charges - payments),
	}


def tax_summary(rows: Iterable[dict]) -> list[dict]:
	"""One line per tax for the folio. Each charge row carries `net_amount` and `taxes` = [{tax, rate, amount}]."""
	summary = {}
	for row in rows or ():
		if row.get("is_void") or row.get("entry_type") == "Payment":
			continue
		for tax in row.get("taxes") or ():
			line = summary.setdefault(
				tax["tax"],
				{
					"tax": tax["tax"],
					"rate": float(tax.get("rate") or 0),
					"taxable_amount": 0.0,
					"tax_amount": 0.0,
				},
			)
			line["taxable_amount"] += float(row.get("net_amount") or 0)
			line["tax_amount"] += float(tax.get("amount") or 0)
	return [
		{**line, "taxable_amount": money(line["taxable_amount"]), "tax_amount": money(line["tax_amount"])}
		for line in summary.values()
	]


def split_amount(amount, mode: str, value) -> tuple[float, float]:
	"""Split a charge in two by percent or amount. Returns (amount that stays, amount that moves)."""
	amount = money(amount)
	if mode == "Percent":
		if not 0 < float(value or 0) < 100:
			raise ValueError("The percentage must be between 0 and 100.")
		moves = money(amount * float(value) / 100)
	else:
		moves = money(value)
	if not moves or abs(moves) >= abs(amount) or (moves > 0) != (amount > 0):
		raise ValueError("The part to move must be smaller than the charge.")
	return money(amount - moves), moves


def route_window(charge_group: str, routing: Iterable[dict]) -> dict:
	"""Folio window (1-4) and payer for a charge: an exact routing line wins, then 'All Charges', else window 1."""
	routing = list(routing or ())
	row = next((r for r in routing if r.get("charge_group") == charge_group), None) or next(
		(r for r in routing if r.get("charge_group") == "All Charges"), None
	)
	if not row:
		return {"window": 1, "bill_to": "Guest"}
	return {"window": int(row.get("folio_window") or 1), "bill_to": row.get("bill_to") or "Guest"}


# ---------------------------------------------------------------- stays
def check_out_departure(arrival, departure, business_date) -> date:
	"""Departure date recorded at check-out: the business date for early departures, but a stay is at least
	one night."""
	arrival, departure, today = to_date(arrival), to_date(departure), to_date(business_date)
	return max(min(departure, today), arrival + timedelta(days=1))


def nights_to_post_at_check_out(nights: Iterable[dict], arrival, business_date) -> list[date]:
	"""Unposted nights a departing guest must still pay: nights before today's business date, plus the first
	night when they leave on the day they arrived."""
	until = max(to_date(business_date), to_date(arrival) + timedelta(days=1))
	return sorted(
		to_date(n["stay_date"]) for n in nights if not n.get("posted") and to_date(n["stay_date"]) < until
	)


def extra_qty_due(extra: dict, night) -> float:
	"""Quantity of a reservation extra to post for a night: every night, or once (on the first night posted)."""
	qty = float(extra.get("qty") or 0)
	posted_until = extra.get("posted_until")
	if extra.get("frequency") == "Once":
		return 0.0 if posted_until else qty
	if posted_until and to_date(posted_until) >= to_date(night):
		return 0.0
	return qty


# ---------------------------------------------------------------- availability and statistics
def free_by_night(
	nights: Iterable, rooms: int, out_of_order: dict | None = None, booked: dict | None = None
) -> dict:
	"""Rooms of a type still free each night: rooms minus out-of-order rooms minus bookings."""
	ooo, taken = out_of_order or {}, booked or {}
	return {night: int(rooms or 0) - int(ooo.get(night, 0)) - int(taken.get(night, 0)) for night in nights}


def sellable(free: dict, overbooking: int = 0) -> bool:
	"""Whether one more room can be sold on every night (with the overbooking allowance)."""
	return all(value + int(overbooking or 0) >= 1 for value in free.values())


def occupancy_stats(total_rooms, out_of_order, rooms_sold, room_revenue, complimentary=0) -> dict:
	"""Occupancy %, ADR (room revenue per paid room sold) and RevPAR (room revenue per available room)."""
	available = max(int(total_rooms or 0) - int(out_of_order or 0), 0)
	sold = int(rooms_sold or 0)
	paid = max(sold - int(complimentary or 0), 0)
	revenue = float(room_revenue or 0)
	return {
		"available": available,
		"occupancy": money(pct(sold, available)),
		"adr": money(revenue / paid) if paid else 0.0,
		"revpar": money(revenue / available) if available else 0.0,
	}


def audit_allowed(business_date, now: datetime, earliest_time) -> tuple[bool, str]:
	"""A business day can be closed once it has (nearly) ended: never ahead of the calendar, and on the same
	calendar day only after the earliest audit time."""
	day = to_date(business_date)
	if day > now.date():
		return False, "future"
	if day == now.date() and now.time() < to_time(earliest_time):
		return False, "too_early"
	return True, ""


def auto_audit_due(business_date, now: datetime, audit_time) -> bool:
	"""The automatic audit closes a business day after midnight, at the audit time (at once when the hotel is
	more than a day behind)."""
	day = to_date(business_date)
	if day >= now.date():
		return False
	if day < now.date() - timedelta(days=1):
		return True
	return now.time() >= to_time(audit_time)


# ---------------------------------------------------------------- housekeeping
def room_ready(housekeeping_status: str, inspection_required: bool = False) -> bool:
	"""Whether a room can be given to an arriving guest."""
	return housekeeping_status == "Inspected" or (housekeeping_status == "Clean" and not inspection_required)


def room_status_after(task_status: str, inspection_result: str | None = None) -> str | None:
	"""Housekeeping status of the room when its task moves to `task_status`."""
	if task_status == "Pending" and inspection_result == "Failed":
		return "Dirty"
	return {"In Progress": "Cleaning", "Done": "Clean", "Inspected": "Inspected"}.get(task_status)


def plan_room_task(
	departing: bool, occupied: bool, nights_stayed: int, housekeeping_status: str, stayover_every: int = 1
) -> str | None:
	"""Which cleaning a room needs on a business day: a departure clean when the guest leaves (or the room is
	vacant and dirty), a stayover clean every `stayover_every` nights for staying guests (0 = on request)."""
	if departing:
		return "Departure Clean"
	if occupied:
		every = int(stayover_every or 0)
		if every and int(nights_stayed or 0) > 0 and int(nights_stayed) % every == 0:
			return "Stayover Clean"
		return None
	if housekeeping_status == "Dirty":
		return "Departure Clean"
	return None


def assign_rooms(
	tasks: Iterable[dict],
	attendants: Iterable[dict],
	loads: dict | None = None,
	floor_switch_cost: float = 2.0,
) -> dict:
	"""Share cleaning tasks between attendants.

	High-priority tasks go first. Each task goes to the attendant with the lowest load, where starting a new
	floor counts as `floor_switch_cost` extra credits (so rooms of a floor stay together), attendants who
	usually work that floor come first, and nobody goes over their credit limit while someone else has room.

	tasks: [{name, room, floor, credits, priority}]; attendants: [{name, floors, max_credits}];
	loads: credits each attendant already has. Returns {task name: attendant name}.
	"""
	attendants = list(attendants or ())
	if not attendants:
		return {}
	load = {a["name"]: float((loads or {}).get(a["name"], 0)) for a in attendants}
	preferred = {
		a["name"]: {str(f).strip() for f in a.get("floors") or () if str(f).strip()} for a in attendants
	}
	limit = {a["name"]: float(a.get("max_credits") or 0) or float("inf") for a in attendants}
	floors_taken = defaultdict(set)
	priority = {"High": 0, "Normal": 1, "Low": 2}
	result = {}

	def room_key(task):
		room = str(task.get("room") or "")
		return (priority.get(task.get("priority"), 1), str(task.get("floor") or ""), len(room), room)

	for task in sorted(tasks or (), key=room_key):
		credits = float(task.get("credits") or 0)
		floor = str(task.get("floor") or "")

		def score(name, credits=credits, floor=floor):
			if preferred[name]:
				floor_rank = 0 if floor in preferred[name] else 2
			else:
				floor_rank = 1
			switch = 0 if floor in floors_taken[name] else floor_switch_cost
			return (load[name] + credits > limit[name], floor_rank, load[name] + switch, name)

		chosen = min(load, key=score)
		result[task["name"]] = chosen
		load[chosen] += credits
		floors_taken[chosen].add(floor)
	return result
