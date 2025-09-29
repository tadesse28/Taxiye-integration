import frappe
import random

# ==============================
# Mock Create Invoice API
# ==============================
@frappe.whitelist(allow_guest=True)
def create_invoice(trip_id=None, driver_id=None, customer_id=None, amount=None):
    """
    Simulates invoice creation in EIMS
    """
    if not trip_id or not amount:
        return {"success": False, "error": "Missing trip_id or amount"}

    invoice_id = f"INV-{random.randint(1000, 9999)}"

    return {
        "success": True,
        "invoice_id": invoice_id,
        "trip_id": trip_id,
        "amount": amount,
        "status": "Invoice created"
    }


@frappe.whitelist(allow_guest=True)
def pay_invoice(invoice_id=None, amount=None):
    if not invoice_id or not amount:
        return {"success": False, "error": "Missing invoice_id or amount"}
    receipt_number = f"REC-{random.randint(1000, 9999)}"
    signed_receipt = ''.join(random.choices(string.ascii_letters + string.digits, k=25))
    return {"success": True, "invoice_id": invoice_id, "receipt_number": receipt_number, "signed_receipt": signed_receipt}
