# Copyright (c) 2025, lid and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import nowdate


class TripSettlement(Document):
	def on_update(self):
		"""Post JE to pay driver on save: Dr Driver Payable (base fare), Cr Bank/Cash."""
		try:
			settings = frappe.get_single("Taxiye Integration Settings")
		except Exception:
			frappe.log_error(title="TripSettlement GL Posting", message="Missing Taxiye Integration Settings")
			return

		bank = settings.bank_cash_account
		driver_payable = settings.driver_payable_account
		if not bank or not driver_payable:
			frappe.log_error(title="TripSettlement GL Posting - Incomplete Accounts", message=frappe.as_json({"bank": bank, "driver_payable": driver_payable}))
			return

		remark = f"Trip Settlement {self.name} for Trip Invoice {self.trip_invoice or ''}"
		exists = frappe.get_all("Journal Entry", filters={"user_remark": remark}, pluck="name")
		if exists:
			return

		je = frappe.new_doc("Journal Entry")
		je.posting_date = nowdate()
		je.user_remark = remark
		je.company = getattr(settings, "company", None)
		# Dr Driver Payable
		je.append("accounts", {
			"account": driver_payable,
			"debit_in_account_currency": float(self.driver_received_amount or 0),
			"reference_type": "Trip Settlement",
			"reference_name": self.name,
		})
		# Cr Bank/Cash
		je.append("accounts", {
			"account": bank,
			"credit_in_account_currency": float(self.driver_received_amount or 0),
			"reference_type": "Trip Settlement",
			"reference_name": self.name,
		})

		try:
			je.insert(ignore_permissions=True)
			je.submit()
		except Exception:
			frappe.log_error(title="TripSettlement JE Submit Failed", message=frappe.get_traceback())
