"""Scheduled jobs."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate, strip_html_tags

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.notify import notify, users_with_role
from hotel_suite.utils.settings import business_date, get_settings

CATCH_UP_DAYS = 3


def run_automatic_night_audits():
	"""Close the business day at the audit time (every 15 minutes, when switched on in the settings)."""
	settings = get_settings()
	if not cint(settings.auto_night_audit):
		return
	for property_name in frappe.get_all("Hotel Property", filters={"is_active": 1}, pluck="name"):
		for _attempt in range(CATCH_UP_DAYS):
			if not calc.auto_audit_due(
				business_date(property_name), now_datetime(), settings.auto_audit_time
			):
				break
			try:
				audit = frappe.new_doc("Night Audit")
				audit.property = property_name
				audit.audit_mode = "Automatic"
				audit.flags.ignore_permissions = True
				audit.insert()
				audit.submit()
				frappe.db.commit()
			except Exception as e:
				frappe.db.rollback()
				frappe.log_error(title=f"HotelSuite: automatic night audit of {property_name} failed")
				notify(
					users_with_role("Hotel Manager", "Night Auditor"),
					_("The automatic night audit of {0} stopped: {1}").format(
						property_name, strip_html_tags(str(e))[:200]
					),
				)
				frappe.db.commit()
				break


def release_expired_holds():
	"""Tentative bookings whose hold date has passed are cancelled, freeing their rooms."""
	from hotel_suite.utils.front_desk import cancel

	today = getdate(nowdate())
	for name in frappe.get_all(
		"Room Reservation",
		filters={"status": "Tentative", "option_date": ("<", today)},
		pluck="name",
	):
		try:
			cancel(name, _("The tentative hold expired"))
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"HotelSuite: could not release hold {name}")


def send_pre_arrival_emails():
	from hotel_suite.utils.emails import send_pre_arrival

	days = cint(get_settings().pre_arrival_days)
	if days <= 0:
		return
	for name in frappe.get_all(
		"Room Reservation",
		filters={
			"status": ("in", ("Tentative", "Confirmed")),
			"arrival_date": add_days(getdate(nowdate()), days),
			"pre_arrival_sent": 0,
			"email": ("is", "set"),
		},
		pluck="name",
	):
		send_pre_arrival(frappe.get_doc("Room Reservation", name))


def remind_overdue_deposits():
	"""Tell the front desk about deposits that are due and unpaid (once per booking)."""
	today = getdate(nowdate())
	overdue = frappe.get_all(
		"Room Reservation",
		filters={
			"status": ("in", ("Tentative", "Confirmed")),
			"deposit_due_date": ("<", today),
			"deposit_required": (">", 0),
			"deposit_reminder_sent": 0,
		},
		fields=["name", "guest_name", "deposit_required", "deposit_paid", "arrival_date"],
	)
	users = users_with_role("Front Desk Agent", "Hotel Manager")
	for row in overdue:
		if flt(row.deposit_paid) + 0.005 >= flt(row.deposit_required):
			continue
		notify(
			users,
			_("Deposit overdue for {0} ({1}), arriving {2}").format(
				row.guest_name, row.name, frappe.format_value(row.arrival_date, {"fieldtype": "Date"})
			),
			doctype="Room Reservation",
			name=row.name,
		)
		frappe.db.set_value("Room Reservation", row.name, "deposit_reminder_sent", 1, update_modified=False)


def refresh_room_service_status():
	from hotel_suite.utils.housekeeping import refresh_room_service_status as refresh

	refresh()
