# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class HotelPaymentMethod(Document):
	def validate(self):
		self.is_cash = int(self.payment_type == "Cash")
		self.is_direct_bill = int(self.payment_type == "Direct Bill")
