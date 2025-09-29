# # Copyright (c) 2025, lid and contributors
# # For license information, please see license.txt

# import json
import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

VAT_RATE = 0.15


class TripInvoice(Document):
	pass


@frappe.whitelist()
def create_trip_payment(trip_invoice):
    # Fetch trip invoice doc
    invoice = frappe.get_doc("Trip Invoice", trip_invoice)

    # Check if payment already exists
    existing = frappe.db.exists("Trip Payment", {"trip_invoice": trip_invoice})
    if existing:
        return existing

    # Create new Trip Payment
    payment = frappe.get_doc({
        "doctype": "Trip Payment",
        "payment_time": frappe.utils.now_datetime(),
        "driver_name": invoice.driver_name,
        "rider_name": invoice.rider_name,
        "payment_mode": "Cash",  # default
        "payment_status": "Unpaid",
        "trip_invoice": trip_invoice,
        "base_fare": invoice.base_fare,
        "commission_amount": invoice.commission_amount,
        "vat_amount": invoice.vat_amount,
        "total_amount": invoice.total_amount
    })
    payment.insert(ignore_permissions=True)
    frappe.db.commit()

    return payment.name










# 	"""Trip Invoice controller.
# 	Responsibilities:
# 	- Pull values from Trip Order and compute amounts
# 	- Push invoice payload to EIMS and store IRN/QR
# 	- Show actions to create Trip Payment and Trip Settlement based on status
# 	"""

# 	def validate(self):
# 		self._pull_from_order()
# 		self._compute_amounts()

# 	# on_submit removed: REST-driven integration, push happens from server events (e.g., payment) or API

# 	def _pull_from_order(self):
# 		if not self.trip_order:
# 			return
# 		order = frappe.get_doc("Trip Order", self.trip_order)
# 		# Only copy if not already set, to allow manual overrides
# 		for f in [
# 			("trip_time", order.trip_time),
# 			("driver_name", order.driver_name),
# 			("rider_name", order.rider_name),
# 			("payment_mode", order.payment_mode),
# 			("payment_status", order.payment_status),
# 			("base_fare", order.base_fare),
# 			("commission_rate", order.commission_rate),
# 			("commission_amount", order.commission_amount),
# 			("vat_amount", order.vat_amount),
# 			("total_amount", order.total_amount),
# 		]:
# 			fname, val = f
# 			if self.get(fname) in (None, "") and val not in (None, ""):
# 				self.set(fname, val)

# 	def _compute_amounts(self):
# 		base = float(self.base_fare or 0)
# 		rate_pct = float(self.commission_rate or 0)
# 		commission = round(base * (rate_pct / 100.0), 2)
# 		vat = round((base + commission) * VAT_RATE, 2)
# 		total = round(base + commission + vat, 2)
# 		self.commission_amount = commission
# 		self.vat_amount = vat
# 		self.total_amount = total


# @frappe.whitelist()
# def push_invoice_to_eims(trip_invoice: str) -> dict:
# 	"""Prepare payload and push to EIMS.
# 	This is a placeholder that logs payload and simulates response.
# 	Replace with real EIMS API call using requests.
# 	"""
# 	doc = frappe.get_doc("Trip Invoice", trip_invoice)
# 	payload = {
# 		"invoice_id": doc.name,
# 		"trip_time": doc.trip_time,
# 		"rider": doc.rider_name,
# 		"driver": doc.driver_name,
# 		"base_fare": float(doc.base_fare or 0),
# 		"commission_rate": float(doc.commission_rate or 0),
# 		"commission_amount": float(doc.commission_amount or 0),
# 		"vat_amount": float(doc.vat_amount or 0),
# 		"total_amount": float(doc.total_amount or 0),
# 		"payment_mode": doc.payment_mode,
# 		"payment_status": doc.payment_status,
# 	}

# 	# TODO: Replace log with requests.post(configured_url, headers=..., json=payload)
# 	frappe.logger().info({"eims_push_payload": payload})

# 	# Simulated successful response from EIMS
# 	response = {"status": "success", "irn": f"IRN-{doc.name}", "signed_qr": f"QR-{doc.name}"}

# 	# Persist IRN and signed QR
# 	frappe.db.set_value("Trip Invoice", doc.name, {
# 		"irn": response.get("irn"),
# 		"signed_qr": response.get("signed_qr"),
# 	})
# 	frappe.db.commit()
# 	return response


# @frappe.whitelist()
# def create_trip_payment(trip_invoice: str) -> str:
# 	"""Create Trip Payment prefilled from Trip Invoice."""
# 	doc = frappe.get_doc("Trip Invoice", trip_invoice)
# 	payment = frappe.new_doc("Trip Payment")
# 	payment.trip_invoice = doc.name
# 	payment.driver_name = doc.driver_name
# 	payment.rider_name = doc.rider_name
# 	payment.payment_mode = doc.payment_mode
# 	payment.payment_status = doc.payment_status
# 	payment.base_fare = doc.base_fare
# 	payment.commission_amount = doc.commission_amount
# 	payment.vat_amount = doc.vat_amount
# 	payment.total_amount = doc.total_amount
# 	payment.payment_time = now_datetime()
# 	payment.insert(ignore_permissions=True)
# 	return payment.name


# @frappe.whitelist()
# def create_trip_settlement(trip_invoice: str) -> str:
# 	"""Create Trip Settlement prefilled from Trip Invoice."""
# 	doc = frappe.get_doc("Trip Invoice", trip_invoice)
# 	settle = frappe.new_doc("Trip Settlement")
# 	settle.trip_invoice = doc.name
# 	settle.settlement_date = now_datetime()
# 	settle.total_amount = doc.total_amount
# 	settle.driver_received_amount = doc.base_fare
# 	settle.tax_provider_commission_amount = doc.commission_amount
# 	settle.vat_amount = doc.vat_amount
# 	settle.insert(ignore_permissions=True)
# 	return settle.name
