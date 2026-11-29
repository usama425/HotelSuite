import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import nowdate

from hotel_suite.utils.settings import erpnext_installed

ROLES = ("Hotel Manager", "Front Desk Agent", "Night Auditor", "Housekeeping Supervisor", "Room Attendant")

PROPERTY = "Main Hotel"
PROPERTY_CODE = "MH"

AMENITIES = (
	"Wi-Fi",
	"Air Conditioning",
	"Flat-Screen TV",
	"Minibar",
	"In-Room Safe",
	"Coffee Machine",
	"Work Desk",
	"Hair Dryer",
	"Bathtub",
	"Balcony",
	"Sofa Bed",
	"Kitchenette",
)

CHARGE_CODES = [
	# code, name, group, default price, front desk can post
	("ROOM", "Room Charge", "Room", 0, 0),
	("BKF", "Breakfast", "Food and Beverage", 15, 1),
	("FNB", "Restaurant", "Food and Beverage", 0, 1),
	("BAR", "Bar", "Food and Beverage", 0, 1),
	("RMSVC", "Room Service", "Food and Beverage", 0, 1),
	("MB-WATER", "Mineral Water", "Minibar", 3, 1),
	("MB-SODA", "Soft Drink", "Minibar", 4, 1),
	("MB-BEER", "Beer", "Minibar", 6, 1),
	("MB-SNACK", "Snacks", "Minibar", 5, 1),
	("LNDRY", "Laundry", "Laundry", 0, 1),
	("SPA", "Spa Treatment", "Spa and Wellness", 0, 1),
	("PHONE", "Telephone", "Telephone", 0, 1),
	("TRANSFER", "Airport Transfer", "Transport", 40, 1),
	("PARK", "Parking (per Night)", "Parking", 15, 1),
	("XBED", "Extra Bed (per Night)", "Miscellaneous", 30, 1),
	("LATE", "Late Check-out", "Fees", 40, 1),
	("CXL", "Cancellation / No-Show Fee", "Fees", 0, 0),
	("CITY", "City Tax", "City Tax", 0, 0),
	("MISC", "Miscellaneous", "Miscellaneous", 0, 1),
]

PAYMENT_METHODS = [
	# name, type, needs a reference, order
	("Cash", "Cash", 0, 1),
	("Credit Card", "Credit Card", 1, 2),
	("Debit Card", "Debit Card", 1, 3),
	("Bank Transfer", "Bank Transfer", 1, 4),
	("Direct Bill", "Direct Bill", 0, 5),
	("Online Prepayment", "Online Prepayment", 1, 6),
]

CHANNELS = [
	# name, type, commission %
	("Walk-in", "Walk-in", 0),
	("Phone", "Phone", 0),
	("Email", "Email", 0),
	("Hotel Website", "Website", 0),
	("Online Travel Agency", "Online Travel Agency", 15),
	("Travel Agent", "Travel Agent", 10),
	("Corporate", "Corporate", 0),
]

POLICIES = [
	{
		"policy_name": "Flexible (48 Hours)",
		"free_cancellation_hours": 48,
		"late_cancellation_fee": "First Night",
		"no_show_fee": "First Night",
		"deposit_rule": "No Deposit",
	},
	{
		"policy_name": "Moderate (7 Days)",
		"free_cancellation_hours": 168,
		"late_cancellation_fee": "Percent of Stay",
		"late_cancellation_value": 50,
		"no_show_fee": "Full Stay",
		"deposit_rule": "First Night",
		"deposit_due_days": 3,
	},
	{
		"policy_name": "Non-Refundable",
		"non_refundable": 1,
		"late_cancellation_fee": "Full Stay",
		"no_show_fee": "Full Stay",
		"deposit_rule": "Full Stay",
		"deposit_due_days": 0,
	},
]

RATE_PLANS = [
	{
		"rate_plan_name": "Best Available Rate",
		"rate_code": "BAR",
		"meal_plan": "Room Only",
		"cancellation_policy": "Flexible (48 Hours)",
		"description": "Our flexible room-only rate.",
	},
	{
		"rate_plan_name": "Bed and Breakfast",
		"rate_code": "BB",
		"meal_plan": "Bed and Breakfast",
		"cancellation_policy": "Flexible (48 Hours)",
		"derived_from": "Best Available Rate",
		"derived_adjustment": 0,
		"inclusions": [{"charge_code": "BKF", "basis": "Per Adult", "amount": 15, "included_in_rate": 0}],
		"description": "Flexible rate with breakfast for every adult.",
	},
	{
		"rate_plan_name": "Non-Refundable Saver",
		"rate_code": "NRF",
		"meal_plan": "Room Only",
		"cancellation_policy": "Non-Refundable",
		"derived_from": "Best Available Rate",
		"derived_adjustment": -12,
		"description": "Save 12%. Paid in full when booking; no refunds.",
	},
	{
		"rate_plan_name": "Corporate",
		"rate_code": "CORP",
		"meal_plan": "Bed and Breakfast",
		"cancellation_policy": "Flexible (48 Hours)",
		"derived_from": "Best Available Rate",
		"derived_adjustment": -15,
		"corporate_only": 1,
		"show_online": 0,
		"inclusions": [{"charge_code": "BKF", "basis": "Per Adult", "amount": 15, "included_in_rate": 1}],
		"description": "Negotiated company rate, breakfast included.",
	},
]


def get_custom_fields() -> dict:
	"""Accounting fields added to HotelSuite's own DocTypes when ERPNext is installed."""
	ro = {"read_only": 1, "no_copy": 1}

	def account(fieldname, label, after, description=None, **extra):
		field = {
			"fieldname": fieldname,
			"fieldtype": "Link",
			"label": label,
			"options": "Account",
			"insert_after": after,
		}
		if description:
			field["description"] = description
		field.update(extra)
		return field

	return {
		"HotelSuite Settings": [
			{
				"fieldname": "accounting_tab",
				"fieldtype": "Tab Break",
				"label": "Accounting",
				"insert_after": "stayover_checklist",
			},
			{
				"fieldname": "accounting_section",
				"fieldtype": "Section Break",
				"label": "ERPNext",
				"insert_after": "accounting_tab",
				"description": "Used to book each Night Audit as a draft Journal Entry.",
			},
			{
				"fieldname": "company",
				"fieldtype": "Link",
				"label": "Company",
				"options": "Company",
				"insert_after": "accounting_section",
			},
			{
				"fieldname": "cost_center",
				"fieldtype": "Link",
				"label": "Cost Center",
				"options": "Cost Center",
				"insert_after": "company",
			},
			{"fieldname": "accounting_column", "fieldtype": "Column Break", "insert_after": "cost_center"},
			account(
				"guest_ledger_account",
				"Guest Ledger Account",
				"accounting_column",
				"Current asset: what in-house guests owe. Charges are debited here, payments credited.",
			),
			account(
				"city_ledger_account",
				"City Ledger Account",
				"guest_ledger_account",
				"Receivable for folios settled on a company's account (direct bill).",
			),
		],
		"Charge Code": [account("income_account", "Income Account", "description")],
		"Hotel Tax": [account("tax_account", "Tax Account", "description")],
		"Hotel Payment Method": [
			account(
				"account",
				"Account",
				"is_direct_bill",
				"Debited with payments taken this way (cash, bank, card clearing).",
			)
		],
		"Hotel Company": [
			{
				"fieldname": "customer",
				"fieldtype": "Link",
				"label": "Customer",
				"options": "Customer",
				"insert_after": "allow_direct_billing",
				"description": "Party of the City Ledger entries for this company.",
			}
		],
		"Night Audit": [
			{
				"fieldname": "journal_entry",
				"fieldtype": "Link",
				"label": "Journal Entry",
				"options": "Journal Entry",
				"insert_after": "audit_log",
				"allow_on_submit": 1,
				**ro,
			}
		],
	}


def sync_custom_fields():
	if erpnext_installed():
		create_custom_fields(get_custom_fields(), update=True)


def after_install():
	create_roles()
	create_masters()
	setup_settings()
	sync_custom_fields()
	frappe.db.commit()
	print(_("HotelSuite installed. Open /desk/hotelsuite to get started."))


def after_migrate():
	# ERPNext may be installed after HotelSuite, so (re)apply the accounting fields on every migrate.
	sync_custom_fields()


def before_tests():
	frappe.clear_cache()
	after_install()


def before_uninstall():
	for doctype, fields in get_custom_fields().items():
		for field in fields:
			frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})


def create_roles():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)


def _insert(doctype: str, name: str, values: dict):
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)


def create_masters():
	if not frappe.db.count("Hotel Property"):
		_insert(
			"Hotel Property",
			PROPERTY,
			{
				"property_name": PROPERTY,
				"property_code": PROPERTY_CODE,
				"check_in_time": "14:00:00",
				"check_out_time": "12:00:00",
				"current_business_date": nowdate(),
			},
		)
	for amenity in AMENITIES:
		_insert("Room Amenity", amenity, {"amenity_name": amenity})
	for code, name, group, price, manual in CHARGE_CODES:
		_insert(
			"Charge Code",
			code,
			{
				"code": code,
				"charge_name": name,
				"charge_group": group,
				"default_rate": price,
				"allow_manual_posting": manual,
			},
		)
	for name, payment_type, reference, order in PAYMENT_METHODS:
		_insert(
			"Hotel Payment Method",
			name,
			{
				"method_name": name,
				"payment_type": payment_type,
				"requires_reference": reference,
				"sort_order": order,
			},
		)
	for name, channel_type, commission in CHANNELS:
		_insert(
			"Booking Channel",
			name,
			{"channel_name": name, "channel_type": channel_type, "commission_percent": commission},
		)
	for policy in POLICIES:
		_insert("Cancellation Policy", policy["policy_name"], policy)
	for plan in RATE_PLANS:
		_insert("Rate Plan", plan["rate_plan_name"], plan)


def setup_settings():
	settings = frappe.get_single("HotelSuite Settings")
	for df in settings.meta.fields:
		if (
			df.default
			and df.fieldtype not in ("Section Break", "Column Break", "Tab Break", "Check")
			and settings.get(df.fieldname) in (None, "", 0)
		):
			settings.set(df.fieldname, df.default)
	defaults = {
		"default_property": frappe.db.get_value(
			"Hotel Property", {"is_active": 1}, "name", order_by="creation asc"
		),
		"room_charge_code": "ROOM",
		"cancellation_charge_code": "CXL",
		"city_tax_charge_code": "CITY",
		"default_rate_plan": "Best Available Rate",
		"default_cancellation_policy": "Flexible (48 Hours)",
	}
	for field, value in defaults.items():
		if (
			not settings.get(field)
			and value
			and frappe.db.exists(settings.meta.get_field(field).options, value)
		):
			settings.set(field, value)
	settings.flags.ignore_mandatory = True
	settings.flags.ignore_permissions = True
	settings.save()
