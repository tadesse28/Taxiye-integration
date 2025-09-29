# # Copyright (c) 2025, lid and contributors
# # For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import nowdate, now_datetime


class TripPayment(Document):
	pass



@frappe.whitelist()
def create_trip_settlement(trip_payment):
    """
    Create Trip Settlement from Trip Payment
    Prefill data from Trip Payment
    Returns the name of the created Trip Settlement
    """
    tp = frappe.get_doc("Trip Payment", trip_payment)

    # Check if a settlement already exists for this Trip Payment
    existing = frappe.db.exists("Trip Settlement", {"trip_invoice": tp.trip_invoice})
    if existing:
        return existing

    ts = frappe.get_doc({
        "doctype": "Trip Settlement",
        "settlement_date": now_datetime(),
        "trip_invoice": tp.trip_invoice,
        "total_amount": tp.total_amount,
        "driver_received_amount": tp.total_amount - tp.vat_amount - tp.commission_amount,
        "tax_provider_commission_amount": tp.commission_amount,
        "vat_amount": tp.vat_amount
    })

    ts.insert(ignore_permissions=True)
    frappe.db.commit()

    return ts.name

#####journal entry creation and GL post
@frappe.whitelist()
def trip_payment_on_update(doc, method):
    # Only run when Paid
    if doc.payment_status != "Paid":
        return

    # Prevent duplicate JEs for the same trip
    if frappe.db.exists("Journal Entry", {"user_remark": f"Trip Payment for {doc.name}"}):
        return

    # Define accounts 
    BANK_ACCOUNT = "Bank Account - L"
    DRIVER_ACCOUNT = "Driver Account - L"
    COMMISSION_ACCOUNT = "Commission Account - L"
    VAT_ACCOUNT = "VAT - L"

    # Create Journal Entry
    je = frappe.new_doc("Journal Entry")
    je.posting_date = nowdate()
    je.voucher_type = "Bank Entry"
    je.user_remark = f"Trip Payment for {doc.name}"

     # Required for Bank Entry
    je.cheque_no = doc.name
    je.cheque_date = nowdate()

    # Debit Bank (total amount received)
    if doc.total_amount and doc.total_amount > 0:
        je.append("accounts", {
            "account": BANK_ACCOUNT,
            "debit_in_account_currency": doc.total_amount
        })

    # Credit Driver (base fare)
    if doc.base_fare and doc.base_fare > 0:
        je.append("accounts", {
            "account": DRIVER_ACCOUNT,
            "credit_in_account_currency": doc.base_fare
        })

    # Credit VAT Account with Commission Amount
    if doc.commission_amount and doc.commission_amount > 0:
        je.append("accounts", {
            "account": VAT_ACCOUNT,
            "credit_in_account_currency": doc.commission_amount
        })

    # Credit Commission Account with VAT Amount
    if doc.vat_amount and doc.vat_amount > 0:
        je.append("accounts", {
            "account": COMMISSION_ACCOUNT,
            "credit_in_account_currency": doc.vat_amount
        })

    # Insert & Submit JE
    je.insert(ignore_permissions=True)
    je.submit()

    # Add comment (since no field in Trip Payment to store JE link)
    doc.add_comment("Comment", f"Journal Entry {je.name} created automatically.")

	
# 	def validate(self):
# 		# Ensure totals are present
# 		if not self.total_amount:
# 			raise frappe.ValidationError("Total Amount is required")

# 	def on_update(self):
# 		"""When marked Paid, automatically post GL and sync invoice status."""
# 		if self.payment_status == "Paid":
# 			# Sync invoice status
# 			if self.trip_invoice:
# 				frappe.db.set_value("Trip Invoice", self.trip_invoice, {"payment_status": "Paid"})
# 				frappe.db.commit()

# 				# If invoice hasn't been sent to EIMS (no IRN), push now
# 				try:
# 					inv = frappe.get_doc("Trip Invoice", self.trip_invoice)
# 					if not inv.irn:
# 						from taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice import push_invoice_to_eims
# 						push_invoice_to_eims(inv.name)
# 				except Exception:
# 					frappe.log_error(title="TripPayment EIMS push on payment failed", message=frappe.get_traceback())

# 			# Avoid duplicate posting by checking existing Journal Entry by remark
# 			remark = f"Trip Payment {self.name} for Trip Invoice {self.trip_invoice or ''}"
# 			exists = frappe.get_all("Journal Entry", filters={"user_remark": remark}, pluck="name")
# 			if exists:
# 				return
# 			self._post_collection_journal_entry(remark)

# 	def _post_collection_journal_entry(self, remark: str):
# 		"""Post JE per requirement:
# 		Cr Creditor (Total Amount)
# 		Dr Driver Account (Base Fare)
# 		Dr Taxiye Commission Account (Commission Amount)
# 		Dr VAT Account (VAT Amount)
# 		"""
# 		try:
# 			settings = frappe.get_single("Taxiye Integration Settings")
# 		except Exception:
# 			frappe.log_error(title="TripPayment GL Posting", message="Missing Taxiye Integration Settings")
# 			return

# 		# Use new settings fields if present, else fallback to previous ones
# 		accounts = {
# 			"creditor": getattr(settings, "creditor_account", None) or getattr(settings, "bank_cash_account", None),
# 			"driver": getattr(settings, "driver_account", None) or getattr(settings, "driver_payable_account", None),
# 			"commission": getattr(settings, "taxiye_commission_account", None) or getattr(settings, "commission_income_account", None),
# 			"vat": getattr(settings, "vat_account", None) or getattr(settings, "vat_payable_account", None),
# 		}
# 		if not all(accounts.values()):
# 			frappe.log_error(title="TripPayment GL Posting - Incomplete Accounts", message=frappe.as_json({"accounts": accounts}))
# 			return

# 		je = frappe.new_doc("Journal Entry")
# 		je.posting_date = nowdate()
# 		je.user_remark = remark
# 		je.company = getattr(settings, "company", None)
# 		# Credit Total Amount to Creditor
# 		je.append("accounts", {
# 			"account": accounts["creditor"],
# 			"credit_in_account_currency": float(self.total_amount or 0),
# 			"reference_type": "Trip Payment",
# 			"reference_name": self.name,
# 		})
# 		# Debit Driver Account (base fare)
# 		je.append("accounts", {
# 			"account": accounts["driver"],
# 			"debit_in_account_currency": float(self.base_fare or 0),
# 			"reference_type": "Trip Payment",
# 			"reference_name": self.name,
# 		})
# 		# Debit Taxiye Commission Account
# 		je.append("accounts", {
# 			"account": accounts["commission"],
# 			"debit_in_account_currency": float(self.commission_amount or 0),
# 			"reference_type": "Trip Payment",
# 			"reference_name": self.name,
# 		})
# 		# Debit VAT Account
# 		je.append("accounts", {
# 			"account": accounts["vat"],
# 			"debit_in_account_currency": float(self.vat_amount or 0),
# 			"reference_type": "Trip Payment",
# 			"reference_name": self.name,
# 		})

# 		try:
# 			je.insert(ignore_permissions=True)
# 			je.submit()
# 		except Exception:
# 			frappe.log_error(title="TripPayment JE Submit Failed", message=frappe.get_traceback())

# 	def on_submit(self):
# 		# Keep for compatibility: ensure invoice is marked Paid
# 		if self.trip_invoice:
# 			frappe.db.set_value("Trip Invoice", self.trip_invoice, {"payment_status": "Paid"})
# 			frappe.db.commit()














# # Copyright (c) 2025, lid and contributors
# # For license information, please see license.txt

# import frappe
# from frappe.model.document import Document
# from frappe.utils import nowdate


# class TripPayment(Document):
# 	def validate(self):
# 		# Ensure totals are present
# 		if not self.total_amount:
# 			frappe.throw("Total Amount is required")

# 	def after_insert(self):
# 		"""Run paid triggers after the document is first created."""
# 		self._run_paid_triggers()

# 	def on_update(self):
# 		"""Run paid triggers every time the document is saved."""
# 		self._run_paid_triggers()

# 	def on_submit(self):
# 		"""Run paid triggers on submission."""
# 		self._run_paid_triggers()

# 	def _run_paid_triggers(self):
# 		"""
# 		Consolidated actions to run when payment_status is 'Paid'.
# 		This method is idempotent and can be called from multiple hooks.
# 		"""
# 		# Only proceed if the status is 'Paid' and the document is saved
# 		if self.payment_status != "Paid" or self.get("__islocal"):
# 			return

# 		# 1. Sync related Trip Invoice status
# 		self._sync_invoice_status()

# 		# 2. Create and post the Journal Entry
# 		self._create_and_post_gl_entry()

# 	def _sync_invoice_status(self):
# 		"""Update the linked invoice's status and attempt to push to EIMS if needed."""
# 		if not self.trip_invoice:
# 			return

# 		# Update invoice payment status
# 		frappe.db.set_value("Trip Invoice", self.trip_invoice, "payment_status", "Paid")
# 		frappe.db.commit()

# 		# If the invoice hasn't been sent to EIMS (no IRN), push it now.
# 		try:
# 			inv = frappe.get_doc("Trip Invoice", self.trip_invoice)
# 			if not inv.irn:
# 				# Dynamically import to avoid circular dependency issues
# 				from taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice import (
# 					push_invoice_to_eims,
# 				)
# 				push_invoice_to_eims(inv.name)
# 		except Exception:
# 			frappe.log_error(
# 				title="TripPayment EIMS Push on Payment Failed", message=frappe.get_traceback()
# 			)

# 	def _create_and_post_gl_entry(self):
# 		"""
# 		Creates and submits a multi-legged journal entry for the collection.
# 		Checks for existence to prevent duplicate entries.
# 		"""
# 		# Define a unique remark to prevent duplicate journal entries
# 		remark = f"Trip Payment {self.name} for Trip Invoice {self.trip_invoice or ''}"
# 		if frappe.db.exists("Journal Entry", {"user_remark": remark, "docstatus": 1}):
# 			# A submitted journal entry for this payment already exists, do nothing.
# 			return

# 		# Fetch required accounts from settings
# 		try:
# 			settings = frappe.get_single("Taxiye Integration Settings")
# 		except (frappe.DoesNotExistError, ModuleNotFoundError) as e:
# 			# Catch ModuleNotFoundError for app installation issues
# 			frappe.log_error(
# 				title="TripPayment GL Posting Failed",
# 				message=f"Could not load 'Taxiye Integration Settings'. Error: {e}. Please ensure the 'taxiye_integration' app is installed correctly and restart the bench.",
# 			)
# 			return

# 		# Use new settings fields with fallbacks
# 		accounts = {
# 			"creditor": getattr(settings, "creditor_account", None)
# 			or getattr(settings, "bank_cash_account", None),
# 			"driver": getattr(settings, "driver_account", None)
# 			or getattr(settings, "driver_payable_account", None),
# 			"commission": getattr(settings, "taxiye_commission_account", None)
# 			or getattr(settings, "commission_income_account", None),
# 			"vat": getattr(settings, "vat_account", None)
# 			or getattr(settings, "vat_payable_account", None),
# 		}

# 		if not all(accounts.values()):
# 			missing = [k for k, v in accounts.items() if not v]
# 			frappe.log_error(
# 				title="TripPayment GL Posting - Incomplete Accounts",
# 				message=f"Missing accounts in Taxiye Integration Settings: {', '.join(missing)}",
# 			)
# 			return

# 		# Build the Journal Entry
# 		je = frappe.new_doc("Journal Entry")
# 		je.posting_date = nowdate()
# 		je.user_remark = remark
# 		je.company = self.company  # Use company from Trip Payment
# 		je.voucher_type = "Journal Entry"

# 		# Append account lines
# 		je.append(
# 			"accounts",
# 			{
# 				"account": accounts["creditor"],
# 				"credit_in_account_currency": self.total_amount or 0,
# 				"reference_type": "Trip Payment",
# 				"reference_name": self.name,
# 			},
# 		)
# 		je.append(
# 			"accounts",
# 			{
# 				"account": accounts["driver"],
# 				"debit_in_account_currency": self.base_fare or 0,
# 				"reference_type": "Trip Payment",
# 				"reference_name": self.name,
# 			},
# 		)
# 		je.append(
# 			"accounts",
# 			{
# 				"account": accounts["commission"],
# 				"debit_in_account_currency": self.commission_amount or 0,
# 				"reference_type": "Trip Payment",
# 				"reference_name": self.name,
# 			},
# 		)
# 		je.append(
# 			"accounts",
# 			{
# 				"account": accounts["vat"],
# 				"debit_in_account_currency": self.vat_amount or 0,
# 				"reference_type": "Trip Payment",
# 				"reference_name": self.name,
# 			},
# 		)

# 		# Insert and submit
# 		try:
# 			je.insert(ignore_permissions=True)
# 			je.submit()
# 			# Optional: Link the JE back to the Trip Payment if a field exists
# 			if self.meta.has_field("journal_entry"):
# 				self.db_set("journal_entry", je.name)

# 		except Exception:
# 			frappe.log_error(title="TripPayment JE Submit Failed", message=frappe.get_traceback())