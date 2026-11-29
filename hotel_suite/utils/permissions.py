"""Role helpers and row-level rules.

Managers do everything; the front desk and night auditors run reservations and folios; the housekeeping
supervisor runs the rooms and tasks; room attendants only see and update the tasks assigned to them.
"""

import frappe
from frappe import _

MANAGER_ROLES = {"System Manager", "Hotel Manager"}
FRONT_OFFICE_ROLES = {"Front Desk Agent", "Night Auditor"}
HOUSEKEEPING_ROLES = {"Housekeeping Supervisor", "Room Attendant"}
APP_ROLES = MANAGER_ROLES | FRONT_OFFICE_ROLES | HOUSEKEEPING_ROLES


def roles(user=None) -> set:
	return set(frappe.get_roles(user or frappe.session.user))


def is_manager(user=None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(roles(user) & MANAGER_ROLES)


def has_any(*wanted, user=None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(roles(user) & (set(wanted) | MANAGER_ROLES))


def require_roles(*wanted, action: str = ""):
	if not has_any(*wanted):
		frappe.throw(
			_("You are not allowed to {0}.").format(action or _("do this")),
			frappe.PermissionError,
		)


def has_app_permission() -> bool:
	return frappe.session.user == "Administrator" or bool(roles() & APP_ROLES)


def is_attendant_only(user=None) -> bool:
	"""A room attendant with no wider role (supervisor, front office, manager)."""
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	user_roles = roles(user)
	return "Room Attendant" in user_roles and not (
		user_roles & (MANAGER_ROLES | FRONT_OFFICE_ROLES | {"Housekeeping Supervisor"})
	)


def housekeeping_task_query(user=None, doctype=None):
	user = user or frappe.session.user
	if not is_attendant_only(user):
		return ""
	return "`tabHousekeeping Task`.`attendant_user` = {}".format(frappe.db.escape(user))


def housekeeping_task_permission(doc, ptype=None, user=None):
	"""Controllers can only take permission away: return True unless a room attendant opens someone else's task."""
	user = user or frappe.session.user
	if not is_attendant_only(user):
		return True
	return doc.get("attendant_user") == user
