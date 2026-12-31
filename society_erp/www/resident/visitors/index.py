import random
import frappe
from frappe import _
from frappe.utils import format_date, today
from society_erp.www.resident.notices.index import get_resident_info


def get_context(context):
    context.is_standalone = bool(frappe.form_dict.get("standalone"))
    if context.is_standalone:
        context.no_header = True
        context.no_sidebar = True

    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login"
        raise frappe.Redirect

    res_info = get_resident_info()
    if not res_info:
        context.not_a_resident = True
        return context

    context.not_a_resident = False
    context.resident_info = res_info
    context.flat_number = res_info.get("flat")
    context.today_date = today()

    # Fetch visitor logs for this resident
    flat = res_info.get("flat")
    logs = frappe.get_all(
        "Visitor Log",
        filters={"resident": flat},
        fields=[
            "name",
            "visitor_name",
            "entry_type",
            "purpose",
            "passcode",
            "expected_date",
            "expected_end_date",
            "status",
            "in_time",
            "out_time",
            "vehicle_number",
            "visitor_photo",
            "creation",
        ],
        order_by="creation desc",
        limit_page_length=50,
    )

    for log in logs:
        log["formatted_expected_date"] = format_date(log.expected_date, "dd-MM-yyyy") if log.expected_date else ""
        log["formatted_end_date"] = format_date(log.expected_end_date, "dd-MM-yyyy") if log.expected_end_date else ""
        log["formatted_in_time"] = frappe.utils.format_datetime(log.in_time, "dd-MM-yyyy HH:mm") if log.in_time else "-"
        log["formatted_out_time"] = frappe.utils.format_datetime(log.out_time, "dd-MM-yyyy HH:mm") if log.out_time else "-"

    context.visitor_logs = logs
    return context


@frappe.whitelist()
def generate_visitor_pass(visitor_name, entry_type="Pre-Approved", purpose="Guest", expected_date=None, expected_end_date=None, vehicle_number=None):
    if frappe.session.user == "Guest":
        frappe.throw(_("Please login to create a visitor pass."), frappe.PermissionError)

    res_info = get_resident_info()
    if not res_info or not res_info.get("flat"):
        frappe.throw(_("No verified flat linked to your account."), frappe.PermissionError)

    flat = res_info.get("flat")
    clean_name = (visitor_name or "").strip()
    if not clean_name:
        frappe.throw(_("Visitor Name is required."))

    if not expected_date:
        expected_date = today()
    if not expected_end_date:
        expected_end_date = expected_date
    if str(expected_date) < str(today()):
        frappe.throw(_("Expected Date cannot be in the past."))
    if str(expected_end_date) < str(expected_date):
        frappe.throw(_("Valid Until date cannot be earlier than Expected Date."))

    allowed_entry_types = ("Pre-Approved", "Delivery", "Service Staff")
    clean_entry_type = entry_type if entry_type in allowed_entry_types else "Pre-Approved"

    # Passcode generation: Flat without spaces + 6 CSPRNG digits
    import secrets
    passcode = f"{flat.replace(' ', '')}-{100000 + secrets.randbelow(900000)}"

    doc = frappe.get_doc({
        "doctype": "Visitor Log",
        "resident": flat,
        "entry_type": clean_entry_type,
        "visitor_name": clean_name,
        "passcode": passcode,
        "expected_date": expected_date,
        "expected_end_date": expected_end_date,
        "status": "Approved",
        "purpose": purpose or "Guest",
        "vehicle_number": (vehicle_number or "").strip().upper() if vehicle_number else None,
    })
    doc.insert(ignore_permissions=True)
    frappe.db.commit()

    return {
        "status": "success",
        "message": _("Visitor pass generated successfully!"),
        "passcode": passcode,
        "pass_id": doc.name,
    }


@frappe.whitelist(methods=["POST"])
def cancel_visitor_pass(visitor_log_id):
    if frappe.session.user == "Guest":
        frappe.throw(_("Please login to continue."), frappe.PermissionError)

    res_info = get_resident_info()
    if not res_info or not res_info.get("flat"):
        frappe.throw(_("No verified flat linked to your account."), frappe.PermissionError)

    doc = frappe.get_doc("Visitor Log", visitor_log_id)
    if doc.resident != res_info.get("flat"):
        frappe.throw(_("You are not authorized to revoke this visitor pass."), frappe.PermissionError)

    if doc.status not in ("Pending", "Approved"):
        frappe.throw(_("Only Pending or Approved visitor passes can be revoked."))

    doc.status = "Denied"
    doc.save(ignore_permissions=True)
    frappe.db.commit()

    return {
        "status": "success",
        "message": _("Visitor pass for {0} has been revoked.").format(doc.visitor_name),
    }
