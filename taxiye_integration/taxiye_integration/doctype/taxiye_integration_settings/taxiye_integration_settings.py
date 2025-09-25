









# from __future__ import annotations

# from typing import Optional, Sequence

# import frappe
# from frappe.utils import flt, nowdate


# def _get_accounts_from_settings() -> dict:
#     """Fetch required account mappings from the single Taxiye Integration Settings."""
#     settings = frappe.get_single("Taxiye Integration Settings")
#     missing = []
#     required = [
#         ("bank_account", "Bank Account"),
#         ("driver_account", "Driver Account"),
#         ("commission_account", "Commission Account"),
#         ("vat", "VAT Account"),
#     ]
#     for fieldname, label in required:
#         if not getattr(settings, fieldname, None):
#             missing.append(label)
#     if missing:
#         raise frappe.ValidationError(
#             f"Please set the following in Taxiye Integration Settings: {', '.join(missing)}"
#         )
#     return {
#         "bank": settings.bank_account,
#         "driver": settings.driver_account,
#         "commission": settings.commission_account,
#         "vat": settings.vat,
#     }


# def _first_value(doc, keys: Sequence[str], default=None):
#     for key in keys:
#         if key in doc and doc.get(key) not in (None, ""):
#             return doc.get(key)
#     return default


# def _find_existing_je_for_reference(reference_type: str, reference_name: str) -> Optional[str]:
#     """Return existing Journal Entry name if any JE Account row references this doc."""
#     rows = frappe.get_all(
#         "Journal Entry Account",
#         filters={"reference_type": reference_type, "reference_name": reference_name},
#         fields=["parent"],
#         limit=1,
#     )
#     return rows[0].parent if rows else None


# def create_journal_entry_for_trip_payment(
#     *,
#     company: str,
#     reference_type: str,
#     reference_name: str,
#     total_amount: float,
#     driver_amount: float,
#     commission_amount: float,
#     vat_amount: float,
#     posting_date: Optional[str] = None,
#     remark: Optional[str] = None,
# ) -> str:
#     """
#     Create and submit a balanced Journal Entry for a paid trip payment.

#     Dr Bank: total_amount
#     Cr Driver: driver_amount
#     Cr Commission: commission_amount
#     Cr VAT: vat_amount

#     total_amount must equal driver_amount + commission_amount + vat_amount within 0.01.
#     Idempotent: if a JE already references the document, returns its name.
#     """
#     existing = _find_existing_je_for_reference(reference_type, reference_name)
#     if existing:
#         return existing

#     total_amount = flt(total_amount)
#     driver_amount = flt(driver_amount)
#     commission_amount = flt(commission_amount)
#     vat_amount = flt(vat_amount)

#     credits_sum = flt(driver_amount + commission_amount + vat_amount)
#     if abs(total_amount - credits_sum) > 0.01:
#         raise frappe.ValidationError(
#             f"Amounts not balanced: total={total_amount} != driver+commission+vat={credits_sum}"
#         )

#     accounts = _get_accounts_from_settings()

#     je = frappe.new_doc("Journal Entry")
#     je.voucher_type = "Journal Entry"
#     je.company = company
#     je.posting_date = posting_date or nowdate()
#     je.user_remark = remark or f"Taxiye trip payment {reference_type} {reference_name}"

#     # Dr Bank
#     je.append(
#         "accounts",
#         {
#             "account": accounts["bank"],
#             "debit_in_account_currency": total_amount,
#             "reference_type": reference_type,
#             "reference_name": reference_name,
#         },
#     )

#     # Cr Driver
#     if driver_amount:
#         je.append(
#             "accounts",
#             {
#                 "account": accounts["driver"],
#                 "credit_in_account_currency": driver_amount,
#                 "reference_type": reference_type,
#                 "reference_name": reference_name,
#             },
#         )

#     # Cr Commission
#     if commission_amount:
#         je.append(
#             "accounts",
#             {
#                 "account": accounts["commission"],
#                 "credit_in_account_currency": commission_amount,
#                 "reference_type": reference_type,
#                 "reference_name": reference_name,
#             },
#         )

#     # Cr VAT
#     if vat_amount:
#         je.append(
#             "accounts",
#             {
#                 "account": accounts["vat"],
#                 "credit_in_account_currency": vat_amount,
#                 "reference_type": reference_type,
#                 "reference_name": reference_name,
#             },
#         )

#     je.insert()
#     je.submit()
#     return je.name


# def handle_trip_payment_event(doc, method=None):
#     """
#     Trigger only when BOTH:
#       - payment_status == 'Paid'
#       - trip_payment_saved is truthy (1/Yes/True)
#     Creates and submits a JE and links back via reference fields.
#     """
#     try:
#         payment_status = str(doc.get("payment_status", "")).strip().lower()
#         is_paid = payment_status == "paid"

#         saved_flag = doc.get("trip_payment_saved")
#         is_saved = saved_flag in (1, "1", True, "Yes", "YES", "yes")

#         if not (is_paid and is_saved):
#             return

#         # Idempotency: skip if a JE already references this doc
#         if _find_existing_je_for_reference(doc.doctype, doc.name):
#             return

#         company = _first_value(doc, ["company"])
#         if not company:
#             frappe.log_error(
#                 f"Company not set on {doc.doctype} {doc.name}",
#                 "Taxiye JE: Missing Company",
#             )
#             return

#         # Amount extraction with common fallbacks; adjust keys if your DocType differs
#         total_amount = _first_value(doc, ["total_amount", "amount", "grand_total", "fare_total"])
#         driver_amount = _first_value(doc, ["driver_amount", "net_to_driver", "driver_share"])
#         commission_amount = _first_value(doc, ["commission_amount", "commission", "platform_fee"])
#         vat_amount = _first_value(doc, ["vat_amount", "vat", "tax", "tax_amount"], 0.0)

#         if total_amount is None or driver_amount is None or commission_amount is None:
#             frappe.log_error(
#                 f"Missing required amounts on {doc.doctype} {doc.name}. "
#                 f"Need total_amount, driver_amount, commission_amount (found total={total_amount}, driver={driver_amount}, commission={commission_amount}).",
#                 "Taxiye JE: Missing Amounts",
#             )
#             return

#         je_name = create_journal_entry_for_trip_payment(
#             company=company,
#             reference_type=doc.doctype,
#             reference_name=doc.name,
#             total_amount=flt(total_amount),
#             driver_amount=flt(driver_amount),
#             commission_amount=flt(commission_amount),
#             vat_amount=flt(vat_amount or 0),
#             posting_date=_first_value(doc, ["posting_date", "transaction_date", "date"]),
#             remark=f"Taxiye trip payment for {doc.doctype} {doc.name}",
#         )

#         # Save JE name back if field exists (optional)
#         try:
#             if getattr(doc, "meta", None) and getattr(doc.meta, "get_field", None) and doc.meta.get_field("journal_entry"):
#                 doc.db_set("journal_entry", je_name, notify=False)
#         except Exception:
#             pass

#         try:
#             doc.add_comment("Info", f"Journal Entry {je_name} created for paid and saved trip payment.")
#         except Exception:
#             pass

#     except frappe.ValidationError:
#         # Propagate validation errors (like unbalanced amounts) for visibility
#         raise
#     except Exception:
#         frappe.log_error(frappe.get_traceback(), "Taxiye JE: Handler Error")
#         # Don't block the doc flow on unexpected errors
#         return