import frappe
from frappe.utils import now_datetime, nowdate, now


@frappe.whitelist(allow_guest=True)
def receive_completed_trip(**kwargs):
    """Webhook endpoint to receive completed trips from Taxiye.
    Expected params (JSON or form):
    - status: should be 'completed'
    - trip_id, driver_name, rider_name, base_fare, commission_rate, payment_mode, trip_time
    """
    status = kwargs.get("status") or frappe.form_dict.get("status")
    if status != "completed":
        frappe.local.response["http_status_code"] = 202
        return {"message": "ignored", "reason": "status not completed"}

    payload = {
        "trip_id": kwargs.get("trip_id") or frappe.form_dict.get("trip_id"),
        "driver_name": kwargs.get("driver_name") or frappe.form_dict.get("driver_name"),
        "rider_name": kwargs.get("rider_name") or frappe.form_dict.get("rider_name"),
        "base_fare": kwargs.get("base_fare") or frappe.form_dict.get("base_fare"),
        "commission_rate": kwargs.get("commission_rate") or frappe.form_dict.get("commission_rate"),
        "payment_mode": kwargs.get("payment_mode") or frappe.form_dict.get("payment_mode") or "Cash",
        "trip_time": kwargs.get("trip_time") or frappe.form_dict.get("trip_time") or now_datetime(),
    }

    # Create Trip Order
    order = frappe.new_doc("Trip Order")
    order.trip_time = payload["trip_time"]
    order.rider_name = payload["rider_name"]
    order.payment_mode = payload["payment_mode"]
    order.payment_status = "Unpaid"
    order.base_fare = float(payload["base_fare"] or 0)
    order.commission_rate = float(payload["commission_rate"] or 0)
    # driver optional creation
    if payload.get("driver_name"):
        # reuse creation logic
        driver_exists = frappe.db.exists("Driver", {"full_name": payload["driver_name"]})
        if driver_exists:
            order.driver_name = driver_exists
        else:
            d = frappe.new_doc("Driver")
            d.full_name = payload["driver_name"]
            d.insert(ignore_permissions=True)
            order.driver_name = d.name
    order.insert(ignore_permissions=True)

    # Create Trip Invoice
    inv = frappe.new_doc("Trip Invoice")
    inv.trip_order = order.name
    inv.insert(ignore_permissions=True)

    return {"message": "created", "trip_order": order.name, "trip_invoice": inv.name}

@frappe.whitelist(allow_guest=True)
def record_trip_payment(trip_invoice: str, payment_mode: str = None, payment_time: str = None) -> dict:
    """REST endpoint to record payment for a trip invoice.
    - Creates Trip Payment with prefilled amounts.
    - Marks Invoice as Paid.
    - Posts GL automatically (server-side logic in doctype).
    - If invoice hasn't been pushed to EIMS, pushes now; then requests signed receipt and sends it to Taxiye.
    Returns created Trip Payment name.
    """
    inv = frappe.get_doc("Trip Invoice", trip_invoice)

    # Create Trip Payment
    payment = frappe.new_doc("Trip Payment")
    payment.trip_invoice = inv.name
    payment.driver_name = inv.driver_name
    payment.rider_name = inv.rider_name
    payment.payment_mode = payment_mode or inv.payment_mode
    payment.payment_status = "Paid"
    payment.base_fare = inv.base_fare
    payment.commission_amount = inv.commission_amount
    payment.vat_amount = inv.vat_amount
    payment.total_amount = inv.total_amount
    payment.payment_time = payment_time or now_datetime()
    payment.insert(ignore_permissions=True)
    payment.save()

    # Push to EIMS if not already pushed
    try:
        inv.reload()
        if not inv.irn:
            from taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice import push_invoice_to_eims
            push_invoice_to_eims(inv.name)
    except Exception:
        frappe.log_error(frappe.get_traceback(), title="record_trip_payment: push to EIMS failed")

    # Request receipt and send to Taxiye
    try:
        from taxiye_integration.taxiye_integration.tasks import _request_signed_receipt, _send_receipt_to_taxiye
        _request_signed_receipt(inv.name)
        _send_receipt_to_taxiye(inv.name)
    except Exception:
        frappe.log_error(frappe.get_traceback(), title="record_trip_payment: receipt flow failed")

    return {"message": "payment_recorded", "trip_payment": payment.name}

@frappe.whitelist(allow_guest=True)
def create_trip_settlement_rest(trip_invoice: str) -> dict:
    """REST endpoint to create a Trip Settlement for a paid invoice and return its name.
    GL posting occurs on save (server-side).
    """
    inv = frappe.get_doc("Trip Invoice", trip_invoice)
    if inv.payment_status != "Paid":
        frappe.throw("Invoice must be Paid before settlement")

    settle = frappe.new_doc("Trip Settlement")
    settle.trip_invoice = inv.name
    settle.settlement_date = now_datetime()
    settle.total_amount = inv.total_amount
    settle.driver_received_amount = inv.base_fare
    settle.tax_provider_commission_amount = inv.commission_amount
    settle.vat_amount = inv.vat_amount
    settle.insert(ignore_permissions=True)
    return {"message": "settlement_created", "trip_settlement": settle.name}




#####journal entry creation and GL post

def trip_payment_on_update(doc, method):
    # Only run when Paid
    if doc.payment_status != "Paid":
        return

    # Prevent duplicate JEs for the same trip
    if frappe.db.exists("Journal Entry", {"user_remark": f"Trip Payment for {doc.name}"}):
        return

    # Define accounts (must exist in your COA)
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



# financial audit log
def trip_payment_audit_log(doc, method):
    """
    Record Financial Audit Log ONLY after the Journal Entry for this Trip Payment exists and is submitted
    """

    # Only run if Paid
    if doc.payment_status != "Paid":
        return

    # Find the Journal Entry created for this Trip Payment
    je_name = frappe.db.get_value(
        "Journal Entry",
        {"user_remark": f"Trip Payment for {doc.name}", "docstatus": 1},  # Only submitted JEs
        "name"
    )

    if not je_name:
        # JE not yet created or not submitted, skip logging
        return

    # Prevent duplicate log for this Trip Payment
    exists = frappe.db.exists(
        "Financial Audit Log",
        {"reference_name": doc.name, "reference_doctype": "Trip Payment"}
    )
    if exists:
        return

    # Insert Financial Audit Log
    frappe.get_doc({
        "doctype": "Financial Audit Log",
        "reference_doctype": "Trip Payment",
        "reference_name": doc.name,
        "linked_journal_entry": je_name,
        "driver_name": doc.driver_name,
        "rider_name": doc.rider_name,
        "trip_invoice": doc.trip_invoice,
        "payment_mode": doc.payment_mode,
        "payment_status": doc.payment_status,
        "payment_time": doc.payment_time,
        "driver_received_amount": doc.base_fare,
        "taxiye_provider_commission_amount": doc.commission_amount,
        "payable_vat_amount_to_govt": doc.vat_amount,
        "total_amount_rider_paid": doc.total_amount,
        "action": f"Journal Entry has been created for this Trip Payment '{doc.name}' and posted to General Ledger.",
        "changed_by": frappe.session.user,
        "changed_on": now()
    }).insert(ignore_permissions=True)

    frappe.msgprint("Journal Entry has been successfully created and logged in financial audit log.")
