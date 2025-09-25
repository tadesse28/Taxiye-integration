# Copyright (c) 2025, lid and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


VAT_RATE = 0.15  # 15%


class TripOrder(Document):
	"""Trip Order
	- Auto-compute commission, VAT and total based on base_fare and commission_rate
	- Basic validation for required fields
	"""

	def validate(self):
		self._validate_required()
		self._compute_amounts()

	def _validate_required(self):
		missing = []
		for f in ["trip_time", "driver_name", "rider_name", "base_fare", "commission_rate"]:
			if not self.get(f) and self.get(f) != 0:
				missing.append(f)
		if missing:
			raise frappe.ValidationError(
				"Missing required fields: {0}".format(", ".join(missing)
			)
		)

	def _compute_amounts(self):
		base = float(self.base_fare or 0)
		rate_pct = float(self.commission_rate or 0)
		# commission_rate is a Percent field (e.g., 10 == 10%)
		commission = round(base * (rate_pct / 100.0), 2)
		vat = round((base + commission) * VAT_RATE, 2)
		total = round(base + commission + vat, 2)

		self.commission_amount = commission
		self.vat_amount = vat
		self.total_amount = total
