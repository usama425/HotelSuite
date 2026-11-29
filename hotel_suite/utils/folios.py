"""Guest folios: posting charges and payments, routing, transfers, splits, voids and settlement.

A reservation can have up to four open folios ("windows"): window 1 is the guest's, the others are opened by
billing instructions (e.g. room and city tax to the company) or by hand. Lines are never edited: mistakes of
the current business day are voided, older ones are corrected with a negative charge.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.permissions import require_roles
from hotel_suite.utils.settings import business_date, get_settings

MAX_WINDOWS = 4


# ---------------------------------------------------------------- folios
def reservation_folios(reservation: str, status: str | None = None) -> list[dict]:
	filters = {"reservation": reservation}
	if status:
		filters["status"] = status
	return frappe.get_all(
		"Guest Folio",
		filters=filters,
		fields=[
			"name",
			"folio_window",
			"status",
			"bill_to",
			"bill_to_name",
			"company",
			"total_charges",
			"total_payments",
			"balance",
			"invoice_no",
		],
		order_by="folio_window asc, creation asc",
	)


def get_folio(reservation, window: int = 1, bill_to: str = "Guest", create: bool = True):
	"""The open folio of a reservation for a window (created when missing)."""
	name = frappe.db.get_value(
		"Guest Folio",
		{"reservation": reservation.name, "folio_window": cint(window) or 1, "status": "Open"},
		"name",
		order_by="creation asc",
	)
	if name:
		return frappe.get_doc("Guest Folio", name)
	if not create:
		return None
	return create_folio(reservation, cint(window) or 1, bill_to)


def create_folio(reservation, window: int | None = None, bill_to: str = "Guest", company: str | None = None):
	used = frappe.get_all("Guest Folio", filters={"reservation": reservation.name}, pluck="folio_window")
	if not window or window in used:
		window = max([cint(w) for w in used] or [0]) + 1
	open_count = frappe.db.count("Guest Folio", {"reservation": reservation.name, "status": "Open"})
	if open_count >= MAX_WINDOWS:
		frappe.throw(_("A reservation can have at most {0} open folios.").format(MAX_WINDOWS))
	if bill_to == "Company":
		company = company or reservation.company
		if not company:
			frappe.throw(
				_("Set the company on reservation {0} to bill a folio to it.").format(reservation.name),
				title=_("Company Needed"),
			)
	folio = frappe.new_doc("Guest Folio")
	folio.update(
		{
			"reservation": reservation.name,
			"folio_window": window,
			"bill_to": bill_to,
			"company": company if bill_to == "Company" else None,
		}
	)
	folio.flags.ignore_permissions = True
	folio.insert()
	return folio


def routed_folio(reservation, charge_group: str, cache: dict | None = None):
	"""The folio a charge group goes to under the reservation's billing instructions."""
	target = calc.route_window(charge_group, [row.as_dict() for row in reservation.get("routing") or []])
	if cache is not None and target["window"] in cache:
		return cache[target["window"]]
	folio = get_folio(reservation, target["window"], target["bill_to"])
	if cache is not None:
		cache[target["window"]] = folio
	return folio


def save_folio(folio, allow_row_changes: bool = False):
	folio.flags.ignore_permissions = True
	folio.flags.allow_postings = True
	folio.flags.allow_row_changes = allow_row_changes
	folio.save()
	return folio


# ---------------------------------------------------------------- postings
def charge_taxes(charge_code: str) -> list[tuple[str, float]]:
	code = frappe.get_cached_doc("Charge Code", charge_code)
	rates = []
	for row in code.taxes:
		values = frappe.get_cached_value("Hotel Tax", row.tax, ["rate", "is_active"], as_dict=True)
		if values and values.is_active and flt(values.rate):
			rates.append((row.tax, flt(values.rate)))
	return rates


def require_open(folio):
	if folio.status != "Open":
		frappe.throw(
			_("Folio {0} is closed. Reopen it (managers) or post to another folio.").format(folio.name),
			title=_("Folio Closed"),
		)


def post_charge(
	folio,
	charge_code: str,
	amount=None,
	*,
	qty=1,
	rate=None,
	description: str | None = None,
	source: str = "Front Desk",
	posting_date=None,
	reference: str | None = None,
	reservation_night: str | None = None,
	save: bool = True,
):
	"""Add a charge line. The amount defaults to qty x price (the charge code's price when none is given).

	With "Rates and Prices Include Tax" on, the amount already contains the tax; otherwise tax is added on top.
	"""
	require_open(folio)
	code = frappe.get_cached_doc("Charge Code", charge_code)
	if not code.is_active:
		frappe.throw(_("Charge {0} is not active.").format(charge_code))
	qty = flt(qty) or 1
	rate = flt(code.default_rate) if rate in (None, "") else flt(rate)
	if amount in (None, ""):
		amount = calc.money(qty * rate)
	split = calc.split_tax(amount, charge_taxes(charge_code), bool(cint(get_settings().rates_include_tax)))
	row = folio.append(
		"transactions",
		{
			"posting_date": posting_date or business_date(folio.property),
			"entry_type": "Charge",
			"charge_code": charge_code,
			"charge_group": code.charge_group,
			"description": (description or code.charge_name)[:140],
			"qty": qty,
			"rate": rate,
			"amount": split["gross"],
			"net_amount": split["net"],
			"tax_amount": split["tax"],
			"tax_detail": json.dumps(split["taxes"]),
			"source": source,
			"reference": reference,
			"reservation_night": reservation_night,
			"posted_on": now_datetime(),
			"posted_by": frappe.session.user,
		},
	)
	if save:
		save_folio(folio)
	return row


def post_payment(
	folio,
	payment_method: str,
	amount,
	*,
	reference: str | None = None,
	description: str | None = None,
	source: str = "Front Desk",
	save: bool = True,
):
	"""Add a payment (a negative amount is a refund)."""
	require_open(folio)
	method = frappe.get_cached_doc("Hotel Payment Method", payment_method)
	amount = calc.money(amount)
	if not amount:
		frappe.throw(_("Enter the amount."))
	if not method.is_active:
		frappe.throw(_("Payment method {0} is not active.").format(payment_method))
	if cint(method.requires_reference) and not reference:
		frappe.throw(_("{0} needs a reference (slip, transfer or voucher number).").format(payment_method))
	if cint(method.is_direct_bill):
		if folio.bill_to != "Company" or not folio.company:
			frappe.throw(_("Only folios billed to a company can be settled on account."))
		if not frappe.db.get_value("Hotel Company", folio.company, "allow_direct_billing"):
			frappe.throw(_("{0} does not have direct billing.").format(folio.company))
	if amount < 0 and not (reference or description):
		frappe.throw(_("Give a reason or reference for the refund."))
	row = folio.append(
		"transactions",
		{
			"posting_date": business_date(folio.property),
			"entry_type": "Payment",
			"payment_method": payment_method,
			"description": (description or (_("Refund") if amount < 0 else method.method_name))[:140],
			"qty": 1,
			"rate": amount,
			"amount": amount,
			"net_amount": amount,
			"tax_amount": 0,
			"source": source,
			"reference": reference,
			"posted_on": now_datetime(),
			"posted_by": frappe.session.user,
		},
	)
	if save:
		save_folio(folio)
	return row


def find_row(folio, row_name: str):
	row = next((r for r in folio.transactions if r.name == row_name), None)
	if not row:
		frappe.throw(_("Line {0} is not on folio {1}.").format(row_name, folio.name))
	return row


def void_transaction(folio, row_name: str, reason: str):
	"""Void a mistake made today. Lines of business days that were already audited cannot be voided."""
	require_open(folio)
	row = find_row(folio, row_name)
	if row.is_void:
		frappe.throw(_("This line is already void."))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for the void."))
	if getdate(row.posting_date) < business_date(folio.property):
		frappe.throw(
			_("This line belongs to a business day that was already closed. Post a correction instead."),
			title=_("Day Closed"),
		)
	row.is_void = 1
	row.void_reason = reason.strip()[:140]
	save_folio(folio, allow_row_changes=True)
	if row.reservation_night:
		frappe.db.set_value(
			"Reservation Night", row.reservation_night, {"posted": 0, "folio": None}, update_modified=False
		)
	return row


def post_correction(folio, row_name: str, amount, reason: str):
	"""Negative charge against an audited line (managers and night auditors)."""
	require_roles("Night Auditor", action=_("post corrections"))
	row = find_row(folio, row_name)
	if row.entry_type != "Charge" or row.is_void:
		frappe.throw(_("Only charges can be corrected."))
	amount = -abs(calc.money(amount))
	if not amount or abs(amount) > abs(flt(row.amount)):
		frappe.throw(_("The correction must be between 0 and the charge ({0}).").format(row.amount))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for the correction."))
	return post_charge(
		folio,
		row.charge_code,
		amount,
		qty=1,
		rate=amount,
		description=_("Correction: {0}").format(reason.strip())[:140],
		reference=row.name,
	)


def _row_values(row) -> dict:
	fields = (
		"posting_date",
		"entry_type",
		"charge_code",
		"payment_method",
		"description",
		"qty",
		"rate",
		"amount",
		"net_amount",
		"tax_amount",
		"tax_detail",
		"charge_group",
		"reference",
		"source",
		"reservation_night",
		"posted_on",
		"posted_by",
	)
	return {field: row.get(field) for field in fields}


def transfer_transactions(folio, row_names: list[str], target):
	"""Move lines to another open folio (another window, or another guest's folio)."""
	if folio.name == target.name:
		frappe.throw(_("Choose a different folio."))
	require_open(folio)
	require_open(target)
	if folio.property != target.property:
		frappe.throw(_("Lines can only move between folios of the same property."))
	rows = [find_row(folio, name) for name in row_names]
	if not rows:
		frappe.throw(_("Select the lines to transfer."))
	for row in rows:
		if row.is_void:
			frappe.throw(_("Void lines cannot be transferred."))
		target.append("transactions", {**_row_values(row), "transferred_from": folio.name})
		folio.remove(row)
	save_folio(target)
	save_folio(folio, allow_row_changes=True)
	for row in rows:
		if row.reservation_night:
			frappe.db.set_value(
				"Reservation Night", row.reservation_night, "folio", target.name, update_modified=False
			)
	return len(rows)


def split_transaction(folio, row_name: str, mode: str, value, target=None):
	"""Split a charge in two (by percent or amount); the second part can go to another folio."""
	require_open(folio)
	row = find_row(folio, row_name)
	if row.entry_type != "Charge" or row.is_void:
		frappe.throw(_("Only charges can be split."))
	try:
		stays, moves = calc.split_amount(row.amount, mode, value)
	except ValueError as e:
		frappe.throw(_(str(e)))
	rates = [(t["tax"], t["rate"]) for t in json.loads(row.tax_detail or "[]")]
	kept = calc.split_tax(stays, rates, inclusive=True)
	moved = calc.split_tax(moves, rates, inclusive=True)
	destination = target or folio
	if target:
		require_open(target)
		if target.name == folio.name:
			destination = folio
	values = _row_values(row)
	row.update(
		{
			"amount": kept["gross"],
			"net_amount": kept["net"],
			"tax_amount": kept["tax"],
			"tax_detail": json.dumps(kept["taxes"]),
			"rate": kept["gross"],
			"qty": 1,
		}
	)
	new_row = destination.append(
		"transactions",
		{
			**values,
			"amount": moved["gross"],
			"net_amount": moved["net"],
			"tax_amount": moved["tax"],
			"tax_detail": json.dumps(moved["taxes"]),
			"rate": moved["gross"],
			"qty": 1,
			"source": "Split",
			"description": (_("{0} (split)").format(row.description or ""))[:140],
			"reservation_night": None,
			"transferred_from": folio.name if destination.name != folio.name else None,
			"posted_on": now_datetime(),
			"posted_by": frappe.session.user,
		},
	)
	if destination.name != folio.name:
		save_folio(destination)
	save_folio(folio, allow_row_changes=True)
	return new_row


# ---------------------------------------------------------------- settlement
def close_folio(folio):
	"""Close a settled folio and give it an invoice number (empty folios close without one)."""
	require_open(folio)
	totals = calc.folio_totals([row.as_dict() for row in folio.transactions])
	if abs(totals["balance"]) >= 0.005:
		frappe.throw(
			_("Folio {0} still has a balance of {1}.").format(
				folio.name, frappe.format_value(totals["balance"], {"fieldtype": "Currency"})
			),
			title=_("Not Settled"),
		)
	has_lines = any(not row.is_void for row in folio.transactions)
	if has_lines and not folio.invoice_no:
		from frappe.model.naming import make_autoname

		folio.invoice_no = make_autoname("INV-.YYYY.-.#####", "Guest Folio")
	folio.status = "Closed"
	folio.closed_on = now_datetime()
	folio.closed_by = frappe.session.user
	folio.closed_business_date = business_date(folio.property)
	save_folio(folio)
	return folio


def reopen_folio(folio, reason: str):
	require_roles(action=_("reopen folios"))
	if folio.status != "Closed":
		frappe.throw(_("Folio {0} is already open.").format(folio.name))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for reopening."))
	folio.status = "Open"
	folio.closed_on = None
	folio.closed_by = None
	folio.closed_business_date = None
	folio.remarks = "\n".join(filter(None, [folio.remarks, _("Reopened: {0}").format(reason.strip())]))
	save_folio(folio)
	return folio


def advance_payments(reservation: str) -> float:
	"""Payments (minus refunds) on all the reservation's folios."""
	value = frappe.db.sql(
		"""select sum(t.amount) from `tabFolio Transaction` t
		join `tabGuest Folio` f on f.name = t.parent and t.parenttype = 'Guest Folio'
		where f.reservation = %s and t.entry_type = 'Payment' and t.is_void = 0""",
		reservation,
	)
	return calc.money(value[0][0] if value and value[0][0] else 0)


def open_balance(reservation: str) -> float:
	value = frappe.db.sql(
		"select sum(balance) from `tabGuest Folio` where reservation = %s and status = 'Open'", reservation
	)
	return calc.money(value[0][0] if value and value[0][0] else 0)
