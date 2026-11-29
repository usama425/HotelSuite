"""Helpers for print formats and email templates."""

import frappe
from frappe.utils import money_in_words as _money_in_words


def get_property(name: str | None = None):
	from hotel_suite.utils.settings import default_property

	name = name or default_property()
	return frappe.get_cached_doc("Hotel Property", name) if name else frappe._dict()


def folio_lines(folio) -> list:
	"""Folio lines to print: void lines left out, in posting order."""
	doc = frappe.get_doc("Guest Folio", folio) if isinstance(folio, str) else folio
	rows = [row for row in doc.transactions if not row.is_void]
	return sorted(rows, key=lambda r: (str(r.posting_date or ""), str(r.posted_on or ""), r.idx))


def money_in_words(amount) -> str:
	return _money_in_words(amount or 0)


def short_time(value) -> str:
	"""HH:MM from a time, timedelta (MariaDB TIME) or string; empty when not set."""
	from hotel_suite.utils.calculations import to_time

	return to_time(value).strftime("%H:%M") if value not in (None, "") else ""
