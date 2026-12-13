"""Desk notifications, realtime events for the room rack and housekeeping board, and optional email."""

import frappe


def can_send_email() -> bool:
	return bool(frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}))


def send_email(recipients, subject, template, args, reference=(None, None), attachments=None) -> bool:
	"""Queue an email; never lets a mail problem break the action that sends it."""
	recipients = sorted({r for r in recipients or [] if r and r not in ("Administrator", "Guest")})
	if not recipients or frappe.flags.in_hotel_demo or not can_send_email():
		return False
	try:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			template=template,
			args=args,
			reference_doctype=reference[0],
			reference_name=reference[1],
			attachments=attachments,
		)
	except Exception:
		frappe.log_error(title="HotelSuite: email failed")
		return False
	else:
		return True


def users_with_role(*role_names: str) -> list[str]:
	users = frappe.get_all(
		"Has Role",
		filters={
			"role": ("in", role_names),
			"parenttype": "User",
			"parent": ("not in", ("Administrator", "Guest")),
		},
		pluck="parent",
		distinct=True,
	)
	return [u for u in users if frappe.db.get_value("User", u, "enabled")]


def notify(
	users, subject: str, message: str | None = None, doctype: str | None = None, name: str | None = None
):
	"""Notification Log entry plus an instant pop-up in the desk (see public/js/hotel_suite.js)."""
	users = sorted({u for u in users or [] if u and u != "Guest"})
	if not users or frappe.flags.in_hotel_demo:
		return
	try:
		from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

		enqueue_create_notification(
			users,
			{
				"type": "Alert",
				"subject": subject,
				"email_content": message or subject,
				"document_type": doctype,
				"document_name": name,
				"from_user": frappe.session.user if frappe.session.user != "Guest" else "Administrator",
			},
		)
	except Exception:
		frappe.log_error(title="HotelSuite: notification failed")
	for user in users:
		frappe.publish_realtime(
			"hotel_alert",
			{"subject": subject, "doctype": doctype, "name": name},
			user=user,
			after_commit=True,
		)


def broadcast(event: str, payload: dict):
	"""Tell every open room rack / housekeeping board to refresh, once the transaction commits."""
	if frappe.flags.in_hotel_demo:
		return
	frappe.publish_realtime(event, payload, after_commit=True)


def rack_changed(property_name: str | None, **payload):
	broadcast("hotel_rack_update", {"property": property_name, **payload})


def rooms_changed(property_name: str | None, **payload):
	broadcast("hotel_housekeeping_update", {"property": property_name, **payload})
