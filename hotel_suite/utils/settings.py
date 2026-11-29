import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from hotel_suite.utils.calculations import WEEKDAYS

SETTINGS = "HotelSuite Settings"


def get_settings():
	return frappe.get_cached_doc(SETTINGS)


def setting(fieldname, default=None):
	value = get_settings().get(fieldname)
	return default if value in (None, "") else value


def settings_link() -> str:
	return '<a href="/desk/hotelsuite-settings">' + _("HotelSuite Settings") + "</a>"


def erpnext_installed() -> bool:
	return "erpnext" in frappe.get_installed_apps()


def default_property() -> str | None:
	name = setting("default_property")
	if name and frappe.db.get_value("Hotel Property", name, "is_active"):
		return name
	return frappe.db.get_value("Hotel Property", {"is_active": 1}, "name", order_by="creation asc")


def require_property(doc) -> str:
	"""Fill an empty property from the settings (or the only active property)."""
	if not doc.get("property"):
		doc.property = default_property()
	if not doc.property:
		frappe.throw(_("Create a Hotel Property first."), title=_("Setup Required"))
	return doc.property


def business_date(property_name: str | None = None):
	"""The property's open hotel day (the night audit moves it on)."""
	property_name = property_name or default_property()
	value = (
		frappe.db.get_value("Hotel Property", property_name, "current_business_date")
		if property_name
		else None
	)
	return getdate(value or nowdate())


def property_times(property_name: str) -> tuple:
	values = frappe.db.get_value(
		"Hotel Property", property_name, ["check_in_time", "check_out_time"], as_dict=True
	)
	return (values.check_in_time if values else None) or "14:00:00", (
		values.check_out_time if values else None
	) or "12:00:00"


def weekend_days() -> list[str]:
	lines = (setting("weekend_nights") or "").splitlines()
	return [line.strip().title() for line in lines if line.strip().title() in WEEKDAYS]


def charge_code_setting(fieldname: str, label: str) -> str:
	"""A charge code chosen in the settings (room charge, fees, city tax)."""
	code = setting(fieldname)
	if not code:
		frappe.throw(
			_("Choose the {0} charge code in {1}.").format(frappe.bold(_(label)), settings_link()),
			title=_("Setup Required"),
		)
	return code
