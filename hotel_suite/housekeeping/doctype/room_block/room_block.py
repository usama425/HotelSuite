# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, formatdate, getdate, now_datetime

from hotel_suite.utils import availability
from hotel_suite.utils.settings import business_date


class RoomBlock(Document):
	def validate(self):
		self.property = frappe.db.get_value("Guest Room", self.room, "property")
		if getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("The block must end on or after its first night."))
		if self.status != "Active":
			return
		overlapping = frappe.db.sql(
			"""select name from `tabRoom Block` where room = %s and status = 'Active' and name != %s
			and from_date <= %s and to_date >= %s""",
			(self.room, self.name or "", getdate(self.to_date), getdate(self.from_date)),
		)
		if overlapping:
			frappe.throw(
				_("Room {0} already has a block on these dates ({1}).").format(self.room, overlapping[0][0])
			)
		if self.block_type == "Out of Order":
			stays = availability.room_conflicts(self.room, self.from_date, add_days(getdate(self.to_date), 1))
			if stays:
				frappe.throw(
					_("Move these bookings to another room first: {0}").format(
						", ".join(
							"{} ({}, {} to {})".format(
								s.name, s.guest_name, formatdate(s.arrival_date), formatdate(s.departure_date)
							)
							for s in stays
						)
					),
					title=_("Room Booked"),
				)

	def on_update(self):
		from hotel_suite.utils.housekeeping import refresh_room_service_status
		from hotel_suite.utils.notify import rack_changed

		refresh_room_service_status(self.property)
		rack_changed(self.property, room=self.room)

	def on_trash(self):
		self.status = "Cancelled"
		self.db_set("status", "Cancelled")
		self.on_update()

	def return_to_service(self, resolution: str | None = None):
		"""End the block today: the room is sellable again from the current business date."""
		if self.status != "Active":
			frappe.throw(_("This block is not active."))
		today = business_date(self.property)
		if getdate(self.from_date) >= today:
			self.status = "Cancelled"
		else:
			self.status = "Completed"
			self.to_date = min(getdate(self.to_date), add_days(today, -1))
		self.returned_on = now_datetime()
		if resolution:
			self.resolution = resolution
		self.save()
		return self
