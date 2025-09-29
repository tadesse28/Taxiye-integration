import frappe
import requests
import json
from frappe.utils import now_datetime

# ==============================
# EIMS Configuration
# ==============================
EIMS_BASE_URL = "http://127.0.0.1:8002"
EIMS_CREATE_INVOICE_PATH = "/api/method/expense_manager.api.create_invoice"
EIMS_PAY_INVOICE_PATH = "/api/method/expense_manager.api.pay_invoice"



# ==============================
# Utility: Call External API
# ==============================
def call_eims_api(endpoint, payload):
    url = f"{EIMS_BASE_URL}{endpoint}"
    headers = {"Content-Type": "application/json"}

    try:
        response = requests.post(url, headers=headers, data=json.dumps(payload), timeout=10)

        if response.status_code == 200:
            return response.json()
        else:
            return {"success": False, "error": f"HTTP {response.status_code}: {response.text}"}

    except Exception as e:
        return {"success": False, "error": str(e)}

# ==============================
# Middleware ERP: Receive Trip Order
# ==============================
@frappe.whitelist(allow_guest=True)
def receive_trip_order(**kwargs):
    """
    Receive completed trip order from Taxiye,
    create & pay invoice via EIMS, then save in ERP.
    """
    try:
        payload = kwargs or frappe.local.form_dict

        # Validate required fields
        required_fields = ["trip_id", "driver_name", "rider_name", "base_fare", "commission_rate", "trip_status"]
        for field in required_fields:
            if field not in payload:
                frappe.local.response.http_status_code = 400
                return {
                    "message": {
                        "success": False,
                        "trip_id": payload.get("trip_id"),
                        "error": f"{field} is required"
                    }
                }

        if payload.get("trip_status").lower() != "completed":
            return {"message": {"success": False, "trip_id": payload.get("trip_id"), "error": "Trip must be completed"}}

        trip_id = payload["trip_id"]
        driver_name = payload["driver_name"]
        rider_name = payload["rider_name"]
        base_fare = float(payload["base_fare"])
        commission_rate = float(payload["commission_rate"])
        payment_mode = payload.get("payment_mode", "Cash")
        payment_status = payload.get("payment_status", "Unpaid")
        trip_time = payload.get("trip_time", str(now_datetime()))

        # Calculate amounts
        commission_amount = base_fare * commission_rate / 100
        vat_amount = (base_fare + commission_amount) * 0.15
        total_amount = base_fare + commission_amount + vat_amount

        # Step 1: Create invoice in EIMS
        invoice_payload = {
            "invoice_number": f"TRIP-{trip_id}",
            "driver_name": driver_name,
            "rider_name": rider_name,
            "base_fare": base_fare,
            "commission_rate": commission_rate,
            "commission_amount": round(commission_amount, 2),
            "vat_amount": round(vat_amount, 2),
            "total_amount": round(total_amount, 2),
            "payment_mode": payment_mode,
            "payment_status": payment_status
        }

        create_response = call_eims_api(EIMS_CREATE_INVOICE_PATH, invoice_payload)
        if "message" in create_response:
            create_response = create_response["message"]

        if not create_response.get("irn"):
            return {"message": {"success": False, "trip_id": trip_id, "error": f"Invoice creation failed: {create_response.get('error', 'No IRN returned')}"}}        

        irn = create_response.get("irn")
        signed_qr = create_response.get("signed_qr")

        # Step 2: Pay invoice
        pay_payload = {"irn": irn, "trip_id": trip_id}
        pay_response = call_eims_api(EIMS_PAY_INVOICE_PATH, pay_payload)
        if "message" in pay_response:
            pay_response = pay_response["message"]

        receipt_number = pay_response.get("receipt_number")
        signed_receipt = pay_response.get("signed_receipt")

        # Step 3: Save Trip Invoice in ERP 
        trip_invoice_doc = frappe.get_doc({
            "doctype": "Trip Invoice",
            "trip_time": trip_time,
            "invoice_number": f"TRIP-{trip_id}",
            "driver_name": driver_name,
            "rider_name": rider_name,
            "payment_mode": payment_mode,
            "payment_status": payment_status,
            "irn": irn,
            "signed_qr": signed_qr,
            "base_fare": base_fare,
            "commission_rate": commission_rate,
            "commission_amount": round(commission_amount, 2),
            "vat_amount": round(vat_amount, 2),
            "total_amount": round(total_amount, 2)
        })
        trip_invoice_doc.insert(ignore_permissions=True)
        frappe.db.commit()

        return {
            "message": {
                "success": True,
                "trip_id": trip_id,
                "invoice_irn": irn,
                "signed_qr": signed_qr,
                # "receipt_number": receipt_number,
                # "signed_receipt": signed_receipt
            }
        }

    except Exception as e:
        frappe.local.response.http_status_code = 500
        return {"message": {"success": False, "trip_id": kwargs.get("trip_id"), "error": str(e)}}

#receipt
@frappe.whitelist()
def process_paid_invoice_hook(doc, method):
    """
    Auto-create Mock Trip Receipt when invoice is paid
    """
    try:
        if doc.payment_status.lower() != "paid":
            return
        
        # Skip if receipt already exists
        if frappe.db.exists("Mock Trip Receipt", {"invoice": doc.name}):
            return
        
        payload = {
            "invoice_id": doc.name,
            "amount": doc.total_amount
        }
        response = call_eims_api("/api/method/expense_manager.api.pay_invoice", payload)
        
        if not response.get("success"):
            frappe.log_error(title="EIMS Payment Failed", message=str(response))
            return
        
        # Create receipt doc
        receipt_doc = frappe.get_doc({
            "doctype": "Mock Trip Receipt",
            "trip_id": doc.name,
            "invoice": doc.name,
            "receipt_number": response.get("receipt_number"),
            "signed_receipt": response.get("signed_receipt"),
            "payment_status": "Paid"
        })
        receipt_doc.insert(ignore_permissions=True)
        frappe.db.commit()
        
        frappe.log_error(title="Trip Receipt Created", message=f"Receipt created for {doc.name}")
        
    except Exception as e:
        frappe.log_error(title="Trip Receipt Processing Error", message=str(e))





 
 
 
# import frappe
# import requests
# from frappe.utils import now_datetime
# from pydantic import BaseModel, Field, ValidationError, validator
# from datetime import datetime
# import time
# from urllib.parse import urljoin

# # ------------------------------
# # 1️⃣ Trip payload validation
# # ------------------------------
# class TripOrderPayload(BaseModel):
#     trip_time: datetime
#     trip_status: str = Field(..., description="Trip status must be 'completed'")
#     trip_id: str
#     driver_name: str
#     rider_name: str
#     base_fare: float
#     commission_rate: float
#     payment_mode: str = "Cash"
#     payment_status: str = "Unpaid"

#     @validator("trip_status")
#     def check_trip_status(cls, v):
#         if v.lower() != "completed":
#             raise ValueError("Trip status must be 'completed'")
#         return v

#     @validator("payment_status")
#     def check_payment_status(cls, v):
#         if v.lower() != "unpaid":
#             raise ValueError("Payment status must be 'Unpaid'")
#         return v

# # ------------------------------
# # 2️⃣ API: Receive completed trip order
# # ------------------------------
# @frappe.whitelist(allow_guest=True)
# def receive_trip_order(**kwargs):
#     try:
#         payload = kwargs or frappe.local.form_dict
#         trip = TripOrderPayload(**payload)  # validate payload

#         # Calculate amounts
#         commission_amount = trip.base_fare * trip.commission_rate / 100
#         vat_amount = (trip.base_fare + commission_amount) * 0.15
#         total_amount = trip.base_fare + commission_amount + vat_amount

#         # Save Trip Order
#         doc = frappe.get_doc({
#             "doctype": "Trip Order",
#             "trip_id": trip.trip_id,
#             "trip_time": trip.trip_time,
#             "trip_status": trip.trip_status,
#             "driver_name": trip.driver_name,
#             "rider_name": trip.rider_name,
#             "base_fare": trip.base_fare,
#             "commission_rate": trip.commission_rate,
#             "commission_amount": round(commission_amount, 2),
#             "vat_amount": round(vat_amount, 2),
#             "total_amount": round(total_amount, 2),
#             "payment_mode": trip.payment_mode,
#             "payment_status": trip.payment_status
#         })
#         doc.insert(ignore_permissions=True)

#         # Send invoice to EIMS
#         invoice_data = send_invoice_to_eims(doc)
#         if not invoice_data:
#             return {"success": False, "trip_id": trip.trip_id, "error": "Invoice creation failed"}

#         # Poll for payment / signed receipt
#         receipt_data = poll_payment_and_receipt(invoice_data.get("irn"), doc.trip_id)
#         if receipt_data:
#             push_signed_receipt_to_taxiye(receipt_data.get("receipt_doc_name"))

#         return {
#             "success": True,
#             "trip_id": trip.trip_id,
#             "invoice_irn": invoice_data.get("irn"),
#             "signed_qr": invoice_data.get("signed_qr"),
#             "receipt_number": receipt_data.get("receipt_number") if receipt_data else None
#         }

#     except ValidationError as e:
#         frappe.local.response.http_status_code = 400
#         return {"error": "Invalid payload", "details": e.errors()}
#     except Exception as e:
#         frappe.local.response.http_status_code = 500
#         return {"error": str(e)}

# # ------------------------------
# # 3️⃣ Send invoice to EIMS (core function)
# # # ------------------------------
# def send_invoice_to_eims(doc, method=None):
#     """
#     Send Trip Order to EIMS and create local Trip Invoice.
#     Returns dict with invoice info or None on failure.
#     """
#     try:
#         settings = frappe.get_single("Taxiye Integration Settings")
#         base = getattr(settings, "eims_base_url", "") or ""
#         path = getattr(settings, "eims_create_invoice_path", "") or ""
#         eims_url = urljoin(base.rstrip('/') + '/', path.lstrip('/')) if (base and path) else ""
#         payload = {
#             "invoice_number": f"TRIP-{doc.trip_id}",
#             "rider_name": doc.rider_name,
#             "driver_name": doc.driver_name,
#             "base_fare": doc.base_fare,
#             "commission_rate": doc.commission_rate,
#             "commission_amount": doc.commission_amount,
#             "vat_amount": doc.vat_amount,
#             "total_amount": doc.total_amount,
#             "payment_mode": doc.payment_mode,
#             "payment_status": doc.payment_status
#         }

#         headers = {}
#         if getattr(settings, "eims_api_key", None):
#             headers["Authorization"] = f"Bearer {settings.eims_api_key}"

#         # Idempotency: use invoice_number header to prevent duplicates server-side if supported
#         headers["Idempotency-Key"] = payload["invoice_number"]

#         if not eims_url:
#             frappe.log_error("EIMS URL not configured in settings")
#             return None

#         # Simple retry with backoff
#         last_exc = None
#         for attempt in range(3):
#             try:
#                 res = requests.post(eims_url, json=payload, headers=headers, timeout=10)
#                 res.raise_for_status()
#                 break
#             except Exception as ex:
#                 last_exc = ex
#                 time.sleep(2 ** attempt)
#         else:
#             frappe.log_error(f"Failed to reach EIMS after retries for Trip {doc.name}: {last_exc}")
#             return None

#         data = res.json()
#         if "message" in data:
#             data = data["message"]

#         if not data or "irn" not in data:
#             frappe.log_error(f"EIMS returned invalid response for Trip {doc.name}: {res.text}")
#             return None

#         # Create Trip Invoice locally
#         invoice_doc = frappe.get_doc({
#             "doctype": "Trip Invoice",
#             "trip_order": doc.name,
#             "invoice_irn": data.get("irn"),
#             "invoice_number": data.get("invoice_number"),
#             "invoice_posting_date": data.get("posting_date"),
#             "signed_qr": data.get("signed_qr"),
#             "payment_status": data.get("status")
#         })
#         invoice_doc.insert(ignore_permissions=True)
#         frappe.db.commit()

#         # Update Trip Order with invoice info
#         frappe.db.set_value("Trip Order", doc.name, {
#             "trip_invoice": invoice_doc.name,
#             "invoice_irn": data.get("irn"),
#             "signed_qr": data.get("signed_qr")
#         })
#         frappe.db.commit()

#         return {
#             "irn": data.get("irn"),
#             "signed_qr": data.get("signed_qr"),
#             "invoice_doc_name": invoice_doc.name
#         }

#     except Exception as e:
#         frappe.log_error(f"Failed to send invoice to EIMS for Trip {doc.name}: {e}")
#         return None

# # ...existing code...
# # # def send_invoice_to_eims(doc, method=None):
# #     """
# #     Send Trip Order to EIMS and create local Trip Invoice.
# #     Returns dict with invoice info or None on failure.
# #     """
# #     try:
# #         settings = frappe.get_single("Taxiye Integration Settings")
# #         base = getattr(settings, "eims_base_url", "") or ""
# #         path = getattr(settings, "eims_create_invoice_path", "") or ""
# #         eims_url = urljoin(base.rstrip('/') + '/', path.lstrip('/')) if (base and path) else ""

# #         payload = {
# #             "invoice_number": f"TRIP-{doc.trip_id}",
# #             "rider_name": doc.rider_name,
# #             "driver_name": doc.driver_name,
# #             "base_fare": float(doc.base_fare or 0),
# #             "commission_rate": float(doc.commission_rate or 0),
# #             "commission_amount": float(doc.commission_amount or 0),
# #             "vat_amount": float(doc.vat_amount or 0),
# #             "total_amount": float(doc.total_amount or 0),
# #             "payment_mode": doc.payment_mode,
# #             "payment_status": doc.payment_status
# #         }

# #         headers = {}
# #         api_key = getattr(settings, "eims_api_key", None)
# #         if api_key:
# #             headers["Authorization"] = f"Bearer {api_key}"
# #         headers["Idempotency-Key"] = payload["invoice_number"]

# #         if not eims_url:
# #             frappe.log_error("EIMS URL not configured in settings", "Taxiye Integration")
# #             return None

# #         last_exc = None
# #         res = None
# #         for attempt in range(3):
# #             try:
# #                 res = requests.post(eims_url, json=payload, headers=headers, timeout=10)
# #                 # Log non-2xx immediately for debugging
# #                 if not res.ok:
# #                     frappe.log_error({
# #                         "title": "EIMS non-2xx response",
# #                         "status_code": res.status_code,
# #                         "response_text": res.text,
# #                         "url": eims_url,
# #                         "payload": payload
# #                     }, "Taxiye Integration")
# #                     res.raise_for_status()
# #                 # parse JSON
# #                 try:
# #                     data = res.json()
# #                 except ValueError:
# #                     frappe.log_error({
# #                         "title": "EIMS response not JSON",
# #                         "response_text": res.text,
# #                         "url": eims_url,
# #                         "payload": payload
# #                     }, "Taxiye Integration")
# #                     raise
# #                 break
# #             except Exception as ex:
# #                 last_exc = ex
# #                 frappe.logger().warning(f"EIMS attempt {attempt+1} failed for Trip {doc.name}: {ex}")
# #                 time.sleep(2 ** attempt)
# #         else:
# #             frappe.log_error(f"Failed to reach EIMS after retries for Trip {doc.name}: {last_exc}", "Taxiye Integration")
# #             return None

# #         # EIMS may wrap payload under "message"
# #         if isinstance(data, dict) and "message" in data:
# #             data = data["message"]

# #         # Validate EIMS response contains IRN
# #         if not data or "irn" not in data:
# #             frappe.log_error({
# #                 "title": "EIMS returned invalid body",
# #                 "response_text": (res.text if res is not None else None),
# #                 "url": eims_url,
# #                 "payload": payload
# #             }, "Taxiye Integration")
# #             return None

# #         # Create Trip Invoice locally using fields that actually exist on the doctype
# #         invoice_doc = frappe.get_doc({
# #             "doctype": "Trip Invoice",
# #             "trip_order": doc.name,
# #             "trip_time": getattr(doc, "trip_time", None),
# #             "driver_name": getattr(doc, "driver_name", None),
# #             "rider_name": getattr(doc, "rider_name", None),
# #             "payment_mode": getattr(doc, "payment_mode", None),
# #             "payment_status": data.get("status") or getattr(doc, "payment_status", None),
# #             "base_fare": getattr(doc, "base_fare", None),
# #             "commission_rate": getattr(doc, "commission_rate", None),
# #             "commission_amount": getattr(doc, "commission_amount", None),
# #             "vat_amount": getattr(doc, "vat_amount", None),
# #             "total_amount": getattr(doc, "total_amount", None),
# #             "irn": data.get("irn"),
# #             "signed_qr": data.get("signed_qr")
# #         })
# #         invoice_doc.insert(ignore_permissions=True)
# #         frappe.db.commit()

# #         # Link Trip Order -> Trip Invoice (only set fields that exist)
# #         frappe.db.set_value("Trip Order", doc.name, "trip_invoice", invoice_doc.name)
# #         frappe.db.commit()

# #         return {
# #             "irn": data.get("irn"),
# #             "signed_qr": data.get("signed_qr"),
# #             "invoice_doc_name": invoice_doc.name
# #         }

# #     except Exception as e:
# #         # Try include response text where available for easier debugging
# #         resp_text = None
# #         try:
# #             resp_text = res.text  # type: ignore[name-defined]
# #         except Exception:
# #             pass
# #         frappe.log_error({
# #             "title": f"Failed to send invoice to EIMS for Trip {getattr(doc, 'name', '')}",
# #             "error": str(e),
# #             "response_text": resp_text
# #         }, "Taxiye Integration")
# #         return None
# # ...existing code...


# # ------------------------------
# # 4️⃣ Poll EIMS for payment / signed receipt
# # ------------------------------
# def poll_payment_and_receipt(irn, trip_id, retries=5, delay=5):
#     settings = frappe.get_single("Taxiye Integration Settings")
#     base = getattr(settings, "eims_base_url", "") or ""
#     path = getattr(settings, "eims_pay_invoice_path", "") or ""
#     eims_url = urljoin(base.rstrip('/') + '/', path.lstrip('/')) if (base and path) else ""
#     headers = {}
#     if getattr(settings, "eims_api_key", None):
#         headers["Authorization"] = f"Bearer {settings.eims_api_key}"
#     for attempt in range(retries):
#         try:
#             if not eims_url:
#                 frappe.log_error("EIMS pay/receipt URL not configured in settings")
#                 return None
#             res = requests.post(eims_url, data={"irn": irn, "trip_id": trip_id}, headers=headers, timeout=10)
#             if res.status_code == 200:
#                 data = res.json()
#                 if data.get("status") == "paid":
#                     receipt_doc = frappe.get_doc({
#                         "doctype": "Trip Receipt",
#                         "trip_order": frappe.db.get_value("Trip Order", {"trip_id": trip_id}),
#                         "receipt_number": data.get("receipt_number"),
#                         "signed_receipt": data.get("signed_receipt"),
#                         "payment_status": data.get("status"),
#                         "payment_time": now_datetime()
#                     })
#                     receipt_doc.insert(ignore_permissions=True)
#                     frappe.db.commit()
#                     return {
#                         "receipt_doc_name": receipt_doc.name,
#                         "receipt_number": data.get("receipt_number"),
#                         "signed_receipt": data.get("signed_receipt")
#                     }
#         except Exception as e:
#             frappe.log_error(f"Polling attempt {attempt+1} failed: {e}")
#         time.sleep(delay)
#     return None

# # ------------------------------
# # 5️⃣ Push signed receipt to Taxiye
# # ------------------------------
# def push_signed_receipt_to_taxiye(receipt_doc_name):
#     try:
#         settings = frappe.get_single("Taxiye Integration Settings")
#         receipt_doc = frappe.get_doc(receipt_doc_name)
#         taxiye_url = getattr(settings, "taxiye_receipt_callback_url", "") or ""
#         payload = {
#             "trip_id": frappe.db.get_value("Trip Order", receipt_doc.trip_order, "trip_id"),
#             "receipt_number": receipt_doc.receipt_number,
#             "signed_receipt": receipt_doc.signed_receipt,
#             "payment_status": receipt_doc.payment_status,
#             "payment_time": str(receipt_doc.payment_time)
#         }
#         headers = {}
#         if getattr(settings, "taxiye_api_key", None):
#             headers["Authorization"] = f"Bearer {settings.taxiye_api_key}"
#         if not taxiye_url:
#             frappe.log_error("Taxiye receipt callback URL not configured in settings")
#             return False
#         # Retry up to 3 times
#         last_exc = None
#         for attempt in range(3):
#             try:
#                 res = requests.post(taxiye_url, json=payload, headers=headers, timeout=10)
#                 res.raise_for_status()
#                 break
#             except Exception as ex:
#                 last_exc = ex
#                 time.sleep(2 ** attempt)
#         else:
#             frappe.log_error(f"Failed to push signed receipt to Taxiye after retries: {last_exc}")
#             return False
#         return True
#     except Exception as e:
#         frappe.log_error(f"Failed to push signed receipt to Taxiye: {e}")
#         return False












# import frappe
# from frappe.utils import now_datetime, nowdate
# from pydantic import BaseModel, Field, ValidationError, validator
# from datetime import datetime


# class TripOrderPayload(BaseModel):
#     trip_time: datetime
#     trip_status: str = Field(..., description="Must be 'completed'")
#     trip_id: str
#     driver_name: str
#     rider_name: str
#     payment_mode: str
#     payment_status: str = Field(..., description="Must be 'Unpaid'")
#     base_fare: float = Field(..., ge=0)
#     commission_rate: float = Field(..., ge=0)

#     @validator("trip_status")
#     def check_trip_status(cls, v):
#         if v.lower() != "completed":
#             raise ValueError("trip_status must be 'completed'")
#         return 

#     @validator("payment_mode")
#     def check_payment_mode(cls, v):
#         allowed = ["Cash", "Bank", "Phone Number"]
#         if v not in allowed:
#             raise ValueError(f"payment_mode must be one of {allowed}")
#         return v

#     @validator("payment_status")
#     def check_payment_status(cls, v):
#         if v != "Unpaid":
#             raise ValueError("payment_status must be 'Unpaid'")
#         return v


# @frappe.whitelist(allow_guest=False)
# def receive_completed_trip(**kwargs):
#     raw_payload = {**frappe.form_dict, **kwargs}

#     # Ensure trip_time is datetime
#     if "trip_time" not in raw_payload or not raw_payload["trip_time"]:
#         raw_payload["trip_time"] = now_datetime()
#     else:
#         if isinstance(raw_payload["trip_time"], str):
#             raw_payload["trip_time"] = datetime.fromisoformat(raw_payload["trip_time"])

#     # Validate payload
#     try:
#         trip_data = TripOrderPayload(**raw_payload)
#     except ValidationError as e:
#         frappe.local.response["http_status_code"] = 400
#         return {"message": "validation_failed", "errors": e.errors()}

#     # Create Trip Order
#     order = frappe.new_doc("Trip Order")
#     order.trip_time = trip_data.trip_time
#     order.trip_status = trip_data.trip_status
#     order.trip_id = trip_data.trip_id
#     order.rider_name = trip_data.rider_name
#     order.payment_mode = trip_data.payment_mode
#     order.payment_status = trip_data.payment_status
#     order.base_fare = trip_data.base_fare
#     order.commission_rate = trip_data.commission_rate

#     # Link driver only if exists
#     if trip_data.driver_name:
#         driver_exists = frappe.db.exists("Driver", {"full_name": trip_data.driver_name})
#         if driver_exists:
#             order.driver_name = driver_exists
#         else:
#             frappe.local.response["http_status_code"] = 400
#             return {
#                 "message": "validation_failed",
#                 "errors": f"Driver '{trip_data.driver_name}' does not exist"
#             }

#     order.insert(ignore_permissions=False)

#     # Create Trip Invoice
#     inv = frappe.new_doc("Trip Invoice")
#     inv.trip_order = order.name
#     inv.insert(ignore_permissions=True)

#     return {
#         "message": "Trip order has been successfully created",
#         "trip_order": order.name,
#         "trip_invoice": inv.name
#     }

# @frappe.whitelist(allow_guest=False)
# def record_trip_payment(trip_invoice: str, payment_mode: str = None, payment_time: str = None) -> dict:
#     """REST endpoint to record payment for a trip invoice.
#     - Creates Trip Payment with prefilled amounts.
#     - Marks Invoice as Paid.
#     - Posts GL automatically (server-side logic in doctype).
#     - If invoice hasn't been pushed to EIMS, pushes now; then requests signed receipt and sends it to Taxiye.
#     Returns created Trip Payment name.
#     """
#     inv = frappe.get_doc("Trip Invoice", trip_invoice)

#     # Create Trip Payment
#     payment = frappe.new_doc("Trip Payment")
#     payment.trip_invoice = inv.name
#     payment.driver_name = inv.driver_name
#     payment.rider_name = inv.rider_name
#     payment.payment_mode = payment_mode or inv.payment_mode
#     payment.payment_status = "Paid"
#     payment.base_fare = inv.base_fare
#     payment.commission_amount = inv.commission_amount
#     payment.vat_amount = inv.vat_amount
#     payment.total_amount = inv.total_amount
#     payment.payment_time = payment_time or now_datetime()
#     payment.insert(ignore_permissions=True)
#     payment.save()

#     # Push to EIMS if not already pushed
#     try:
#         inv.reload()
#         if not inv.irn:
#             from taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice import push_invoice_to_eims
#             push_invoice_to_eims(inv.name)
#     except Exception:
#         frappe.log_error(frappe.get_traceback(), title="record_trip_payment: push to EIMS failed")

#     # Request receipt and send to Taxiye
#     try:
#         from taxiye_integration.taxiye_integration.tasks import _request_signed_receipt, _send_receipt_to_taxiye
#         _request_signed_receipt(inv.name)
#         _send_receipt_to_taxiye(inv.name)
#     except Exception:
#         frappe.log_error(frappe.get_traceback(), title="record_trip_payment: receipt flow failed")

#     return {"message": "payment_recorded", "trip_payment": payment.name}

# @frappe.whitelist(allow_guest=True)
# def create_trip_settlement_rest(trip_invoice: str) -> dict:
#     """REST endpoint to create a Trip Settlement for a paid invoice and return its name.
#     GL posting occurs on save (server-side).
#     """
#     inv = frappe.get_doc("Trip Invoice", trip_invoice)
#     if inv.payment_status != "Paid":
#         frappe.throw("Invoice must be Paid before settlement")

#     settle = frappe.new_doc("Trip Settlement")
#     settle.trip_invoice = inv.name
#     settle.settlement_date = now_datetime()
#     settle.total_amount = inv.total_amount
#     settle.driver_received_amount = inv.base_fare
#     settle.tax_provider_commission_amount = inv.commission_amount
#     settle.vat_amount = inv.vat_amount
#     settle.insert(ignore_permissions=True)
#     return {"message": "settlement_created", "trip_settlement": settle.name}




# #####journal entry creation and GL post

# def trip_payment_on_update(doc, method):
#     # Only run when Paid
#     if doc.payment_status != "Paid":
#         return

#     # Prevent duplicate JEs for the same trip
#     if frappe.db.exists("Journal Entry", {"user_remark": f"Trip Payment for {doc.name}"}):
#         return

#     # Define accounts 
#     BANK_ACCOUNT = "Bank Account - L"
#     DRIVER_ACCOUNT = "Driver Account - L"
#     COMMISSION_ACCOUNT = "Commission Account - L"
#     VAT_ACCOUNT = "VAT - L"

#     # Create Journal Entry
#     je = frappe.new_doc("Journal Entry")
#     je.posting_date = nowdate()
#     je.voucher_type = "Bank Entry"
#     je.user_remark = f"Trip Payment for {doc.name}"

#      # Required for Bank Entry
#     je.cheque_no = doc.name
#     je.cheque_date = nowdate()

#     # Debit Bank (total amount received)
#     if doc.total_amount and doc.total_amount > 0:
#         je.append("accounts", {
#             "account": BANK_ACCOUNT,
#             "debit_in_account_currency": doc.total_amount
#         })

#     # Credit Driver (base fare)
#     if doc.base_fare and doc.base_fare > 0:
#         je.append("accounts", {
#             "account": DRIVER_ACCOUNT,
#             "credit_in_account_currency": doc.base_fare
#         })

#     # Credit VAT Account with Commission Amount
#     if doc.commission_amount and doc.commission_amount > 0:
#         je.append("accounts", {
#             "account": VAT_ACCOUNT,
#             "credit_in_account_currency": doc.commission_amount
#         })

#     # Credit Commission Account with VAT Amount
#     if doc.vat_amount and doc.vat_amount > 0:
#         je.append("accounts", {
#             "account": COMMISSION_ACCOUNT,
#             "credit_in_account_currency": doc.vat_amount
#         })

#     # Insert & Submit JE
#     je.insert(ignore_permissions=True)
#     je.submit()

#     # Add comment (since no field in Trip Payment to store JE link)
#     doc.add_comment("Comment", f"Journal Entry {je.name} created automatically.")



# # financial audit log
# def trip_payment_audit_log(doc, method):
#     """
#     Record Financial Audit Log ONLY after the Journal Entry for this Trip Payment exists and is submitted
#     """

#     # Only run if Paid
#     if doc.payment_status != "Paid":
#         return

#     # Find the Journal Entry created for this Trip Payment
#     je_name = frappe.db.get_value(
#         "Journal Entry",
#         {"user_remark": f"Trip Payment for {doc.name}", "docstatus": 1},  # Only submitted JEs
#         "name"
#     )

#     if not je_name:
#         # JE not yet created or not submitted, skip logging
#         return

#     # Prevent duplicate log for this Trip Payment
#     exists = frappe.db.exists(
#         "Financial Audit Log",
#         {"reference_name": doc.name, "reference_doctype": "Trip Payment"}
#     )
#     if exists:
#         return

#     # Insert Financial Audit Log
#     frappe.get_doc({
#         "doctype": "Financial Audit Log",
#         "reference_doctype": "Trip Payment",
#         "reference_name": doc.name,
#         "linked_journal_entry": je_name,
#         "driver_name": doc.driver_name,
#         "rider_name": doc.rider_name,
#         "trip_invoice": doc.trip_invoice,
#         "payment_mode": doc.payment_mode,
#         "payment_status": doc.payment_status,
#         "payment_time": doc.payment_time,
#         "driver_received_amount": doc.base_fare,
#         "taxiye_provider_commission_amount": doc.commission_amount,
#         "payable_vat_amount_to_govt": doc.vat_amount,
#         "total_amount_rider_paid": doc.total_amount,
#         "action": f"Journal Entry has been created for this Trip Payment '{doc.name}' and posted to General Ledger.",
#         "changed_by": frappe.session.user,
#         "changed_on": now_datetime()
#     }).insert(ignore_permissions=True)

#     frappe.msgprint("Journal Entry has been successfully created and logged in financial audit log.")




