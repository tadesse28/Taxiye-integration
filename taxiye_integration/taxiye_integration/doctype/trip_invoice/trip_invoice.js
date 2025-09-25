// Copyright (c) 2025, lid and contributors
// For license information, please see license.txt

frappe.ui.form.on("Trip Invoice", {
	refresh(frm) {
		// Payment action: open Trip Payment prefilled from this invoice when unpaid
		if (frm.doc.docstatus < 2 && frm.doc.payment_status !== "Paid") {
			frm.add_custom_button("Payment", () => {
				frappe.call({
					method: "taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice.create_trip_payment",
					args: { trip_invoice: frm.doc.name },
					callback: (r) => {
						frappe.set_route("Form", "Trip Payment", r.message);
					}
				});
			}, __("Actions"));
		}

			}
});
