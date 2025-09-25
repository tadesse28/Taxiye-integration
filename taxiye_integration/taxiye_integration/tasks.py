import frappe
from frappe.utils import now_datetime

VAT_RATE = 0.15


def _calc_amounts(base_fare: float, commission_rate: float):
    commission = round(base_fare * (commission_rate / 100.0), 2)
    vat = round((base_fare + commission) * VAT_RATE, 2)
    total = round(base_fare + commission + vat, 2)
    return commission, vat, total


def _fetch_completed_trips_from_taxiye() -> list[dict]:
    """Placeholder for Taxiye API call returning list of completed trips.
    Each item contains at minimum: trip_id, driver_name, rider_name, base_fare, trip_time, commission_rate, payment_mode
    """
    # TODO: Implement real API call with app settings
    return []


def _create_or_get_driver(driver_full_name: str) -> str:
    if not driver_full_name:
        return ""
    exists = frappe.db.exists("Driver", {"full_name": driver_full_name})
    if exists:
        return exists
    d = frappe.new_doc("Driver")
    d.full_name = driver_full_name
    d.insert(ignore_permissions=True)
    return d.name


def _create_trip_order_from_payload(p: dict) -> str:
    driver = _create_or_get_driver(p.get("driver_name"))
    order = frappe.new_doc("Trip Order")
    order.trip_time = p.get("trip_time") or now_datetime()
    order.driver_name = driver
    order.rider_name = p.get("rider_name")
    order.payment_mode = p.get("payment_mode") or "Cash"
    order.payment_status = "Unpaid"
    order.base_fare = float(p.get("base_fare") or 0)
    order.commission_rate = float(p.get("commission_rate") or 0)
    # validate() will compute amounts
    order.insert(ignore_permissions=True)
    return order.name


def _create_trip_invoice_from_order(order_name: str) -> str:
    order = frappe.get_doc("Trip Order", order_name)
    inv = frappe.new_doc("Trip Invoice")
    inv.trip_order = order.name
    # validate() will pull and compute
    inv.insert(ignore_permissions=True)
    return inv.name


def _push_to_eims_and_store(inv_name: str):
    from taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice import push_invoice_to_eims
    try:
        push_invoice_to_eims(inv_name)
    except Exception:
        frappe.log_error(frappe.get_traceback(), title=f"EIMS push failed {inv_name}")


@frappe.whitelist()
def _request_signed_receipt(inv_name: str):
	"""Placeholder: After payment, request signed receipt and create Trip Receipt doc."""
	inv = frappe.get_doc("Trip Invoice", inv_name)
	if not inv.irn:
		return
	# Simulate receipt from EIMS
	receipt = frappe.new_doc("Trip Receipt")
	receipt.trip_invoice = inv.name
	receipt.trip_time = inv.trip_time
	receipt.rider_name = inv.rider_name
	receipt.driver_name = inv.driver_name
	receipt.payment_mode = inv.payment_mode
	receipt.payment_status = inv.payment_status
	receipt.irn = inv.irn
	receipt.signed_qr = inv.signed_qr
	receipt.base_fare = inv.base_fare
	receipt.commission_rate = inv.commission_rate
	receipt.commission_amount = inv.commission_amount
	receipt.vat_amount = inv.vat_amount
	receipt.total_amount = inv.total_amount
	receipt.insert(ignore_permissions=True)


@frappe.whitelist()
def _send_receipt_to_taxiye(inv_name: str):
	"""Placeholder to send signed receipt back to Taxiye."""
	inv = frappe.get_doc("Trip Invoice", inv_name)
	if not (inv.irn and inv.signed_qr):
		return
	payload = {
		"invoice_id": inv.name,
		"irn": inv.irn,
		"signed_qr": inv.signed_qr,
		"rider": inv.rider_name,
		"driver": inv.driver_name,
		"total": float(inv.total_amount or 0),
	}
	# TODO: Implement API call to Taxiye
	frappe.logger().info({"send_receipt_to_taxiye": payload})


def sync_completed_trips():
    """Hourly job:
    - Fetch completed trips from Taxiye
    - Create Trip Orders and Trip Invoices
    - Push to EIMS (invoice)
    """
    trips = _fetch_completed_trips_from_taxiye()
    if not trips:
        return
    for p in trips:
        try:
            order_name = _create_trip_order_from_payload(p)
            inv_name = _create_trip_invoice_from_order(order_name)
            _push_to_eims_and_store(inv_name)
        except Exception:
            frappe.log_error(frappe.get_traceback(), title="Sync completed trip failed")
