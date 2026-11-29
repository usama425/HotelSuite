"""Rate plans: nightly prices, packages, stay rules and the wording of cancellation policies."""

import frappe
from frappe import _
from frappe.utils import cint, flt, formatdate, getdate, nowdate

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import weekend_days

MAX_DERIVED_DEPTH = 5


def plan_chain(rate_plan: str) -> list:
	"""The plan, the plan it is priced from, and so on, ending with the plan that has its own rates."""
	chain, seen = [], set()
	name = rate_plan
	while name:
		if name in seen or len(chain) > MAX_DERIVED_DEPTH:
			frappe.throw(_("Rate plan {0} is priced from itself.").format(frappe.bold(rate_plan)))
		seen.add(name)
		plan = frappe.get_cached_doc("Rate Plan", name)
		chain.append(plan)
		name = plan.derived_from
	return chain


def pricing_context(rate_plan: str, room_type: str) -> dict:
	"""What the pure pricing functions need for a rate plan and room type."""
	chain = plan_chain(rate_plan)
	own_rates = chain[-1]
	room = frappe.get_cached_doc("Room Type", room_type)
	return {
		"rows": [row.as_dict() for row in own_rates.rates],
		"weekend_days": weekend_days(),
		"base_occupancy": cint(room.base_occupancy) or 2,
		"rack_rate": flt(room.rack_rate),
		"extra_adult_rate": flt(room.extra_adult_rate),
		"extra_child_rate": flt(room.extra_child_rate),
		"adjustment": calc.combine_adjustments([plan.derived_adjustment for plan in chain[:-1]]),
		# packages belong to the plan itself; derived plans do not inherit them
		"inclusions": [row.as_dict() for row in chain[0].inclusions],
	}


def quote(
	rate_plan: str,
	room_type: str,
	arrival,
	departure,
	adults: int,
	children: int = 0,
	manual_rate=None,
) -> dict:
	"""Every night of a stay priced, with the packages charged on top of each night."""
	context = pricing_context(rate_plan, room_type)
	inclusions = context["inclusions"]
	if manual_rate is not None:
		context.update(
			{
				"rows": [{"room_type": room_type, "rate": flt(manual_rate)}],
				"weekend_days": (),
				"base_occupancy": 99,
				"adjustment": 0,
			}
		)
	result = calc.quote_stay(arrival, departure, room_type, adults, children, **context)
	for night in result["nights"]:
		split = calc.split_night(night["rate"] or 0, inclusions, adults, children)
		night["package_amount"] = split["extra"]
		night["included_amount"] = split["included"]
		night["valid"] = split["valid"]
	result["inclusions"] = inclusions
	return result


def plan_problems(
	rate_plan: str,
	arrival,
	departure,
	quoted: dict,
	booked_on=None,
	company: str | None = None,
	online: bool = False,
) -> list[str]:
	"""Reasons a rate plan cannot be sold for a stay (empty list = fine)."""
	plan = frappe.get_cached_doc("Rate Plan", rate_plan)
	arrival, departure = getdate(arrival), getdate(departure)
	problems = []
	if not plan.is_active:
		problems.append(_("Rate plan {0} is not active.").format(rate_plan))
	if online and (not plan.show_online or plan.corporate_only):
		problems.append(_("Rate plan {0} is not sold online.").format(rate_plan))
	if plan.corporate_only and not online:
		if not company:
			problems.append(_("Rate plan {0} is for company bookings only.").format(rate_plan))
	last_night = calc.stay_nights(arrival, departure)[-1] if departure > arrival else arrival
	if plan.valid_from and arrival < getdate(plan.valid_from):
		problems.append(
			_("Rate plan {0} is for stays from {1}.").format(rate_plan, formatdate(plan.valid_from))
		)
	if plan.valid_to and last_night > getdate(plan.valid_to):
		problems.append(
			_("Rate plan {0} is for stays until {1}.").format(rate_plan, formatdate(plan.valid_to))
		)
	min_stay = max(cint(plan.min_stay), cint(quoted.get("min_stay")))
	if quoted["count"] < min_stay:
		problems.append(_("Rate plan {0} needs a stay of at least {1} nights.").format(rate_plan, min_stay))
	if cint(plan.max_stay) and quoted["count"] > cint(plan.max_stay):
		problems.append(_("Rate plan {0} allows at most {1} nights.").format(rate_plan, cint(plan.max_stay)))
	if cint(plan.min_advance_days):
		ahead = calc.lead_days(booked_on or nowdate(), arrival)
		if ahead < cint(plan.min_advance_days):
			problems.append(
				_("Rate plan {0} must be booked at least {1} days ahead.").format(
					rate_plan, cint(plan.min_advance_days)
				)
			)
	if quoted.get("closed"):
		problems.append(
			_("Rate plan {0} is closed on {1}.").format(
				rate_plan, ", ".join(formatdate(d) for d in quoted["closed"])
			)
		)
	short = [n["night"] for n in quoted["nights"] if not n["closed"] and not n.get("valid", True)]
	if short:
		problems.append(
			_("The packages of rate plan {0} cost more than the room rate on {1}.").format(
				rate_plan, ", ".join(formatdate(d) for d in short)
			)
		)
	return problems


def default_rate_plan(company: str | None = None, channel: str | None = None) -> str | None:
	if company:
		plan = frappe.db.get_value("Hotel Company", company, "rate_plan")
		if plan:
			return plan
	if channel:
		plan = frappe.db.get_value("Booking Channel", channel, "default_rate_plan")
		if plan:
			return plan
	plan = frappe.db.get_single_value("HotelSuite Settings", "default_rate_plan")
	if plan:
		return plan
	return frappe.db.get_value(
		"Rate Plan", {"is_active": 1, "corporate_only": 0}, "name", order_by="creation asc"
	)


# ---------------------------------------------------------------- cancellation policies
def policy_dict(policy_name: str | None) -> dict:
	if not policy_name:
		return {}
	return frappe.get_cached_doc("Cancellation Policy", policy_name).as_dict()


def _rule_text(rule: str | None, value) -> str:
	if rule == "First Night":
		return _("the first night")
	if rule == "Percent of Stay":
		return _("{0}% of the stay").format(flt(value))
	if rule == "Full Stay":
		return _("the full stay")
	if rule == "Fixed Amount":
		return _("a fee of {0}").format(frappe.format_value(flt(value), {"fieldtype": "Currency"}))
	return ""


def policy_summary(policy: dict) -> str:
	"""The policy in a few plain sentences for guests and confirmations."""
	if not policy:
		return ""
	parts = []
	if policy.get("non_refundable"):
		parts.append(
			_(
				"Non-refundable: the full stay is charged if the booking is cancelled or the guest does not arrive."
			)
		)
	else:
		hours = cint(policy.get("free_cancellation_hours"))
		if hours:
			parts.append(
				_("Free cancellation until {0} hours before the check-in time on the day of arrival.").format(
					hours
				)
			)
		else:
			parts.append(_("Free cancellation until the check-in time on the day of arrival."))
		late = _rule_text(policy.get("late_cancellation_fee"), policy.get("late_cancellation_value"))
		parts.append(
			_("After that, {0} is charged.").format(late) if late else _("Later cancellations are free.")
		)
		no_show = _rule_text(policy.get("no_show_fee"), policy.get("no_show_value"))
		parts.append(
			_("No-shows are charged {0}.").format(no_show) if no_show else _("No-shows are not charged.")
		)
	deposit = policy.get("deposit_rule")
	if deposit and deposit != "No Deposit":
		amount = _rule_text(deposit, policy.get("deposit_value"))
		days = cint(policy.get("deposit_due_days"))
		if days:
			parts.append(_("A deposit of {0} is due within {1} days of booking.").format(amount, days))
		else:
			parts.append(_("A deposit of {0} is due when booking.").format(amount))
	return " ".join(parts)
