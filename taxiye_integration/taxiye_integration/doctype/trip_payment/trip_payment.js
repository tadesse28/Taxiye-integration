// Copyright (c) 2025, lid and contributors
// For license information, please see license.txt

frappe.ui.form.on("Trip Payment", {
	refresh(frm) {
		// Show Settlement when Paid
		if (frm.doc.payment_status === "Paid" && frm.doc.trip_invoice) {
			frm.add_custom_button("Settlement", () => {
				frappe.call({
					method: "taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice.create_trip_settlement",
					args: { trip_invoice: frm.doc.trip_invoice },
					callback: (r) => {
						frappe.set_route("Form", "Trip Settlement", r.message);
					}
				});
			}, __("Actions"));

			// View menu: GL
			frm.add_custom_button("General Ledger", () => {
				frappe.db.get_value("Journal Entry",
					{ "user_remark": `Trip Payment for ${frm.doc.name}` },
					"name",
					(r) => {
						if (r && r.name) {
							frappe.set_route("query-report", "General Ledger", {
								voucher_type: "Journal Entry",
								voucher_no: r.name
							});
						} else {
							frappe.msgprint("No Journal Entry found for this Trip Payment.");
						}
					}
				);
			}, __("View"));

		}
	},
	payment_status(frm) {
		// When status changes to Paid, expose Settlement immediately
		if (frm.doc.payment_status === "Paid" && frm.doc.trip_invoice) {
			frm.add_custom_button("Settlement", () => {
				frappe.call({
					method: "taxiye_integration.taxiye_integration.doctype.trip_invoice.trip_invoice.create_trip_settlement",
					args: { trip_invoice: frm.doc.trip_invoice },
					callback: (r) => {
						frappe.set_route("Form", "Trip Settlement", r.message);
					}
				});
			}, __("Actions"));
		}
	}
});
