"""Optional ERPNext accounting.

With ERPNext installed, a submitted Night Audit can be booked as one draft Journal Entry for an accountant to
review. The charges posted that business day are debited to the Guest Ledger and credited to each charge
code's income account (net of tax) and to each tax's account; payments are debited to their payment method's
account and credited to the Guest Ledger; settlements on a company's account (direct bill) are debited to the
City Ledger with the company's customer as the party. Without ERPNext none of this runs: the accounting fields
do not exist, the button is hidden and the Journal Entry hooks never fire.
"""

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, get_link_to_form

from hotel_suite.utils import calculations as calc
from hotel_suite.utils.settings import erpnext_installed, get_settings, settings_link


def _require(value, label, where=None):
	if not value:
		frappe.throw(
			_("Set {0} in {1}.").format(
				frappe.bold(_(label)), where or (settings_link() + " (" + _("Accounting tab") + ")")
			),
			title=_("Setup Required"),
		)
	return value


def make_night_audit_journal_entry(audit) -> str:
	if not erpnext_installed():
		frappe.throw(_("Install ERPNext to book night audits in accounts."))
	if not audit.meta.has_field("journal_entry"):
		frappe.throw(_("Run bench migrate to add the accounting fields."))
	if audit.docstatus != 1:
		frappe.throw(_("Submit the night audit first."))
	if audit.get("journal_entry") and frappe.db.get_value(
		"Journal Entry", audit.journal_entry, "docstatus"
	) in (0, 1):
		frappe.throw(_("Journal Entry {0} already exists for this day.").format(audit.journal_entry))
	settings = get_settings()
	company = _require(settings.get("company"), "Company")
	cost_center = settings.get("cost_center") or frappe.get_cached_value("Company", company, "cost_center")
	guest_ledger = _require(settings.get("guest_ledger_account"), "Guest Ledger Account")

	lines = frappe.db.sql(
		"""select t.entry_type, t.charge_code, t.payment_method, t.amount, t.net_amount, t.tax_detail, f.company
		from `tabFolio Transaction` t join `tabGuest Folio` f on f.name = t.parent and t.parenttype = 'Guest Folio'
		where f.property = %s and t.posting_date = %s and t.is_void = 0""",
		(audit.property, audit.business_date),
		as_dict=True,
	)
	if not lines:
		frappe.throw(_("Nothing was posted on this business day."))
	income, taxes, payments, city = (
		defaultdict(float),
		defaultdict(float),
		defaultdict(float),
		defaultdict(float),
	)
	ledger = 0.0
	for line in lines:
		if line.entry_type == "Charge":
			income[line.charge_code] += flt(line.net_amount)
			for tax in json.loads(line.tax_detail or "[]"):
				taxes[tax["tax"]] += flt(tax["amount"])
			ledger += flt(line.amount)
		else:
			if frappe.get_cached_value("Hotel Payment Method", line.payment_method, "is_direct_bill"):
				city[line.company] += flt(line.amount)
			else:
				payments[line.payment_method] += flt(line.amount)
			ledger -= flt(line.amount)

	rows = []

	def add(account, amount, party_type=None, party=None):
		"""Positive amounts are debits, negative ones credits."""
		amount = calc.money(amount)
		if not amount:
			return
		row = {
			"account": account,
			"debit_in_account_currency": amount if amount > 0 else 0,
			"credit_in_account_currency": -amount if amount < 0 else 0,
			"cost_center": cost_center,
		}
		if party:
			row.update({"party_type": party_type, "party": party})
		rows.append(row)

	for code, amount in income.items():
		account = frappe.db.get_value("Charge Code", code, "income_account")
		_require(
			account, _("the income account of charge {0}").format(code), get_link_to_form("Charge Code", code)
		)
		add(account, -amount)
	for tax, amount in taxes.items():
		account = frappe.db.get_value("Hotel Tax", tax, "tax_account")
		_require(account, _("the account of tax {0}").format(tax), get_link_to_form("Hotel Tax", tax))
		add(account, -amount)
	for method, amount in payments.items():
		account = frappe.db.get_value("Hotel Payment Method", method, "account")
		_require(
			account,
			_("the account of payment method {0}").format(method),
			get_link_to_form("Hotel Payment Method", method),
		)
		add(account, amount)
	if city:
		city_ledger = _require(settings.get("city_ledger_account"), "City Ledger Account")
		receivable = frappe.get_cached_value("Account", city_ledger, "account_type") == "Receivable"
		for company_name, amount in city.items():
			customer = (
				frappe.db.get_value("Hotel Company", company_name, "customer") if company_name else None
			)
			if receivable:
				_require(
					customer,
					_("the customer of company {0}").format(company_name),
					get_link_to_form("Hotel Company", company_name),
				)
				add(city_ledger, amount, "Customer", customer)
			else:
				add(city_ledger, amount)
	add(guest_ledger, ledger)

	difference = calc.money(
		sum(r["debit_in_account_currency"] for r in rows) - sum(r["credit_in_account_currency"] for r in rows)
	)
	if difference:
		# rounding of the per-line taxes: settle it on the guest ledger line
		add(guest_ledger, -difference)
	je = frappe.new_doc("Journal Entry")
	je.update(
		{
			"voucher_type": "Journal Entry",
			"company": company,
			"posting_date": audit.business_date,
			"user_remark": _("Night audit {0}: {1}, {2}").format(
				audit.name, audit.property, frappe.format_value(audit.business_date, {"fieldtype": "Date"})
			),
		}
	)
	for row in rows:
		je.append("accounts", row)
	je.flags.ignore_permissions = True
	je.insert()
	audit.db_set("journal_entry", je.name)
	return je.name


def on_journal_entry_cancel(doc, method=None):
	"""Free the Night Audit so the day can be booked again (and let the cancel through)."""
	doc.ignore_linked_doctypes = (*tuple(doc.get("ignore_linked_doctypes") or ()), "Night Audit")
	_unlink(doc)


def on_journal_entry_trash(doc, method=None):
	_unlink(doc)


def _unlink(doc):
	if frappe.db.has_column("Night Audit", "journal_entry"):
		frappe.db.sql("update `tabNight Audit` set journal_entry = null where journal_entry = %s", doc.name)
