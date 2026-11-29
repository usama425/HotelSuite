# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate, nowdate

from hotel_suite.tests.factories import PROPERTY, book, folio, room, sample_hotel
from hotel_suite.utils import front_desk, housekeeping


class TestHousekeepingTask(FrappeTestCase):
	def setUp(self):
		sample_hotel()
		self.today = getdate(nowdate())
		for name, floors in (("Test Attendant A", "1"), ("Test Attendant B", "2")):
			if not frappe.db.exists("Housekeeping Attendant", name):
				frappe.get_doc(
					{
						"doctype": "Housekeeping Attendant",
						"attendant_name": name,
						"property": PROPERTY,
						"floors": floors,
					}
				).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback()

	def test_dirty_rooms_get_tasks_shared_by_floor(self):
		housekeeping.set_room_status(room("101"), "Dirty")
		housekeeping.set_room_status(room("201"), "Dirty")
		self.assertEqual(housekeeping.generate_tasks(PROPERTY, self.today), 2)
		tasks = {
			t.room: t
			for t in frappe.get_all(
				"Housekeeping Task", filters={"property": PROPERTY}, fields=["room", "attendant", "task_type"]
			)
		}
		self.assertEqual(tasks[room("101")].attendant, "Test Attendant A")
		self.assertEqual(tasks[room("201")].attendant, "Test Attendant B")
		self.assertEqual(tasks[room("101")].task_type, "Departure Clean")
		# running it again does not duplicate tasks
		self.assertEqual(housekeeping.generate_tasks(PROPERTY, self.today), 0)

	def test_finishing_cleans_the_room_and_charges_the_minibar(self):
		stay = book(number="103")
		front_desk.check_in(stay.name)
		task = housekeeping.create_task(room("103"), PROPERTY, self.today, "Stayover Clean")
		task.append("minibar", {"charge_code": "MB-WATER", "qty": 2})
		task.save()
		housekeeping.start_task(task.name)
		self.assertEqual(frappe.db.get_value("Guest Room", room("103"), "housekeeping_status"), "Cleaning")
		housekeeping.finish_task(task.name)
		self.assertEqual(frappe.db.get_value("Guest Room", room("103"), "housekeeping_status"), "Clean")
		self.assertEqual(folio(stay.name).total_charges, 6)

	def test_a_failed_inspection_sends_the_room_back(self):
		task = housekeeping.create_task(room("104"), PROPERTY, self.today, "Departure Clean")
		housekeeping.finish_task(task.name)
		housekeeping.inspect_task(task.name, 0, "Bathroom not done")
		task.reload()
		self.assertEqual(
			(task.status, task.inspection_result, task.failed_inspections), ("Pending", "Failed", 1)
		)
		self.assertEqual(frappe.db.get_value("Guest Room", room("104"), "housekeeping_status"), "Dirty")
		housekeeping.finish_task(task.name)
		housekeeping.inspect_task(task.name, 1)
		self.assertEqual(frappe.db.get_value("Guest Room", room("104"), "housekeeping_status"), "Inspected")

	def test_minibar_needs_a_guest_in_the_room(self):
		task = housekeeping.create_task(room("102"), PROPERTY, self.today, "Departure Clean")
		task.append("minibar", {"charge_code": "MB-SODA", "qty": 1})
		task.save()
		with self.assertRaises(frappe.ValidationError):
			housekeeping.finish_task(task.name)
