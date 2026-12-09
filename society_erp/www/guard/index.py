import base64
import frappe
from frappe import _
from frappe.utils import format_date, now_datetime, today
from frappe.utils.file_manager import save_file


def _attach_visitor_photo_from_data_url(doc, photo_data_url):
    """Decode a client-resized data URL and save as a private File on Visitor Log.visitor_photo."""
    if not photo_data_url or not isinstance(photo_data_url, str):
        return
    raw = photo_data_url.strip()
    if not raw.startswith("data:image/") or ";base64," not in raw:
        return
    try:
        header, b64 = raw.split(";base64,", 1)
        ext = "png" if "png" in header.lower() else "jpg"
        content = base64.b64decode(b64)
        if not content or len(content) > 2 * 1024 * 1024:
            return
        orig_user = frappe.session.user
        try:
            frappe.set_user("Administrator")
            file_doc = save_file(
                f"{doc.name}.{ext}",
                content,
                "Visitor Log",
                doc.name,
                is_private=1,
                df="visitor_photo",
            )
        finally:
            frappe.set_user(orig_user)
        frappe.db.set_value("Visitor Log", doc.name, "visitor_photo", file_doc.file_url)
    except Exception as e:
        frappe.log_error(title="Visitor Photo Save Error", message=f"{doc.name}: {e}")


def check_guard_access(user=None):
    """Allow Security Guard, Security Supervisor, System Manager, Administrator, or AoA Committee."""
    user = user or frappe.session.user
    if not user or user == "Guest":
        return False

    roles = set(frappe.get_roles(user))
    if user == "Administrator" or roles & {"System Manager", "Security Guard", "Security Supervisor"}:
        return True

    user_email = user.strip().lower()
    aoa_members = frappe.get_all(
        "Owners",
        filters={"active": 1, "is_aoa_member": 1},
        fields=["email", "linked_user", "name"],
    )
    for m in aoa_members:
        if (m.linked_user and m.linked_user.strip().lower() == user_email) or (
            m.email and m.email.strip().lower() == user_email
        ):
            return True

    return False


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/guard"
        raise frappe.Redirect

    if not check_guard_access():
        context.access_denied = True
        context.title = _("Access Denied - Security Gate Portal")
        return context

    context.access_denied = False
    context.title = _("Security Gate Portal")
    context.flats = frappe.get_all("Customer", pluck="name", order_by="name asc")
    context.today_date = today()
    return context


@frappe.whitelist()
def get_guard_dashboard_data():
    if not check_guard_access():
        frappe.throw(_("Access Denied: Security Guard authorization required."), frappe.PermissionError)

    cur_date = today()

    visitors = frappe.get_all(
        "Visitor Log",
        filters={"expected_date": ["<=", cur_date]},
        or_filters=[
            ["expected_date", "=", cur_date],
            ["status", "in", ["Pending", "Approved", "Entered"]],
        ],
        fields=[
            "name",
            "resident",
            "entry_type",
            "visitor_name",
            "passcode",
            "expected_date",
            "expected_end_date",
            "status",
            "in_time",
            "out_time",
            "purpose",
            "vehicle_number",
            "visitor_photo",
            "creation",
        ],
        order_by="creation desc",
        limit_page_length=150,
    )
    flats = {v.resident for v in visitors if v.resident}
    flat_contacts = {}
    if flats:
        if frappe.get_meta("Customer").has_field("custom_intercom_number"):
            for c in frappe.get_all(
                "Customer",
                filters={"name": ["in", list(flats)]},
                fields=["name", "custom_intercom_number"],
            ):
                if c.name and c.custom_intercom_number:
                    flat_contacts[c.name] = {
                        "name": f"Flat {c.name} Intercom",
                        "phone": str(c.custom_intercom_number).strip(),
                        "type": "Intercom",
                    }
        for t in frappe.get_all(
            "Tenants",
            filters={"flat": ["in", list(flats)], "active": 1},
            fields=["flat", "tenant_name", "mobile_no"],
        ):
            if t.flat and t.mobile_no and t.flat not in flat_contacts:
                flat_contacts[t.flat] = {"name": t.tenant_name, "phone": t.mobile_no, "type": "Phone"}
        for o in frappe.get_all(
            "Owners",
            filters={"flat": ["in", list(flats)], "active": 1},
            fields=["flat", "owner_name", "mobile_no"],
        ):
            if o.flat and o.mobile_no and o.flat not in flat_contacts:
                flat_contacts[o.flat] = {"name": o.owner_name, "phone": o.mobile_no, "type": "Phone"}

    for v in visitors:
        v["formatted_date"] = format_date(v.expected_date, "dd-MM-yyyy") if v.expected_date else "-"
        v["in_time_str"] = str(v.in_time)[11:16] if v.in_time else ""
        v["out_time_str"] = str(v.out_time)[11:16] if v.out_time else ""
        contact = flat_contacts.get(v.resident) or {}
        v["resident_phone"] = contact.get("phone") or ""
        v["resident_contact_name"] = contact.get("name") or ""
        v["resident_contact_type"] = contact.get("type") or ""

    permits = frappe.get_all(
        "Work Permit",
        filters={
            "status": "Approved",
            "start_date": ["<=", cur_date],
            "end_date": [">=", cur_date],
        },
        fields=["name", "flat_number", "contractor_name", "contractor_phone", "work_type", "start_date", "end_date"],
        order_by="flat_number asc",
        limit_page_length=100,
    )
    permit_names = [p.name for p in permits]
    passes_by_permit = {}
    if permit_names:
        for wp in frappe.get_all(
            "Worker Pass",
            filters={"work_permit": ["in", permit_names], "status": "Active"},
            fields=["name", "work_permit", "worker_name", "worker_phone", "passcode"],
            order_by="worker_name asc",
        ):
            passes_by_permit.setdefault(wp.work_permit, []).append(wp)

    for p in permits:
        p["formatted_end"] = format_date(p.end_date, "dd-MM-yyyy") if p.end_date else "-"
        p["passes"] = passes_by_permit.get(p.name, [])

    vehicles = frappe.get_all(
        "Resident Vehicle",
        filters={"approval_status": "Approved"},
        fields=[
            "name",
            "flat",
            "registration_number",
            "vehicle_type",
            "make",
            "model",
            "color",
            "parking_slot",
            "sticker_handed_over",
        ],
        order_by="flat asc",
        limit_page_length=500,
    )

    return {
        "visitors": visitors,
        "permits": permits,
        "vehicles": vehicles,
        "counts": {
            "pending": sum(1 for v in visitors if v.status == "Pending"),
            "approved": sum(1 for v in visitors if v.status == "Approved"),
            "entered": sum(1 for v in visitors if v.status == "Entered"),
            "permits": len(permits),
            "vehicles": len(vehicles),
        },
    }


@frappe.whitelist()
def verify_gate_passcode(passcode):
    if not check_guard_access():
        frappe.throw(_("Access Denied: Security Guard authorization required."), frappe.PermissionError)

    code = (passcode or "").strip()
    if not code:
        frappe.throw(_("Please enter a passcode."))

    cur_date = today()
    visitor = frappe.db.get_value(
        "Visitor Log",
        {"passcode": code},
        ["name", "resident", "visitor_name", "purpose", "status", "expected_date", "expected_end_date", "vehicle_number"],
        as_dict=True,
    )
    if visitor:
        in_window = True
        if visitor.expected_date and str(visitor.expected_date) > cur_date:
            in_window = False
        if visitor.expected_end_date and str(visitor.expected_end_date) < cur_date:
            in_window = False
        return {
            "valid": visitor.status in ("Approved", "Pre-Approved") and in_window,
            "type": "Visitor",
            "docname": visitor.name,
            "flat": visitor.resident,
            "name": visitor.visitor_name,
            "purpose": visitor.purpose,
            "status": visitor.status,
            "vehicle_number": visitor.vehicle_number or "",
            "valid_dates": f"{format_date(visitor.expected_date, 'dd-MM-yyyy') if visitor.expected_date else '-'}",
        }

    worker = frappe.db.get_value(
        "Worker Pass",
        {"passcode": code},
        ["name", "work_permit", "worker_name", "worker_phone", "status"],
        as_dict=True,
    )
    if worker:
        permit = (
            frappe.db.get_value(
                "Work Permit",
                worker.work_permit,
                ["name", "flat_number", "contractor_name", "work_type", "status", "start_date", "end_date"],
                as_dict=True,
            )
            if worker.work_permit
            else None
        )
        in_window = bool(
            permit
            and permit.status == "Approved"
            and (not permit.start_date or str(permit.start_date) <= cur_date)
            and (not permit.end_date or str(permit.end_date) >= cur_date)
        )
        return {
            "valid": worker.status == "Active" and in_window,
            "type": "Contractor Worker",
            "docname": worker.name,
            "flat": permit.flat_number if permit else "-",
            "name": worker.worker_name,
            "contractor": permit.contractor_name if permit else "-",
            "work_type": permit.work_type if permit else "-",
            "status": f"Worker: {worker.status} | Permit: {permit.status if permit else 'None'}",
            "valid_dates": f"{format_date(permit.end_date, 'dd-MM-yyyy') if permit and permit.end_date else '-'}",
        }

    return {"valid": False, "message": _("No matching Visitor or Worker Pass found for passcode '{0}'.").format(code)}


@frappe.whitelist(methods=["POST"])
def log_walkin_visitor(flat, visitor_name, purpose="Guest", entry_type="Walk-in", vehicle_number=None, visitor_photo_data=None):
    if not check_guard_access():
        frappe.throw(_("Access Denied: Security Guard authorization required."), frappe.PermissionError)

    flat = (flat or "").strip()
    visitor_name = (visitor_name or "").strip()
    if not flat or not frappe.db.exists("Customer", flat):
        frappe.throw(_("Please select a valid Flat."))
    if not visitor_name:
        frappe.throw(_("Visitor Name is required."))

    doc = frappe.get_doc({
        "doctype": "Visitor Log",
        "resident": flat,
        "visitor_name": visitor_name,
        "purpose": purpose or "Guest",
        "entry_type": entry_type or "Walk-in",
        "vehicle_number": (vehicle_number or "").strip().upper() or None,
        "expected_date": today(),
        "status": "Pending",
    })
    doc.insert(ignore_permissions=True)
    if visitor_photo_data:
        _attach_visitor_photo_from_data_url(doc, visitor_photo_data)
    frappe.db.commit()

    return {
        "status": "success",
        "name": doc.name,
        "message": _("Walk-in visitor logged for {0}. Resident has been notified for approval.").format(flat),
    }


@frappe.whitelist(methods=["POST"])
def update_visitor_gate_status(visitor_log_id, action, visitor_photo_data=None):
    if not check_guard_access():
        frappe.throw(_("Access Denied: Security Guard authorization required."), frappe.PermissionError)

    if action not in ("Entered", "Exited"):
        frappe.throw(_("Invalid gate action."))

    doc = frappe.get_doc("Visitor Log", visitor_log_id)
    if action == "Entered":
        if doc.status not in ("Approved", "Pre-Approved"):
            frappe.throw(_("Visitor must be Approved by the resident before checking in (current status: {0}).").format(doc.status))
        doc.status = "Entered"
        doc.in_time = now_datetime()
    elif action == "Exited":
        if doc.status != "Entered":
            frappe.throw(_("Only Entered visitors can be marked as Exited."))
        doc.status = "Exited"
        doc.out_time = now_datetime()

    doc.save(ignore_permissions=True)
    if action == "Entered" and visitor_photo_data:
        _attach_visitor_photo_from_data_url(doc, visitor_photo_data)
    frappe.db.commit()

    return {
        "status": "success",
        "message": _("Visitor {0} marked as {1}.").format(doc.visitor_name, action),
    }


@frappe.whitelist(methods=["POST"])
def log_worker_gate_entry(worker_pass_id, visitor_photo_data=None):
    if not check_guard_access():
        frappe.throw(_("Access Denied: Security Guard authorization required."), frappe.PermissionError)

    wp = frappe.get_doc("Worker Pass", worker_pass_id)
    if wp.status != "Active":
        frappe.throw(_("Worker Pass is not active (status: {0}).").format(wp.status))

    permit = frappe.get_doc("Work Permit", wp.work_permit) if wp.work_permit else None
    cur_date = today()
    if not permit or permit.status != "Approved":
        frappe.throw(_("Linked Work Permit is not Approved."))
    if (permit.start_date and str(permit.start_date) > cur_date) or (permit.end_date and str(permit.end_date) < cur_date):
        frappe.throw(_("Work Permit is outside its valid date range ({0} to {1}).").format(permit.start_date, permit.end_date))

    log = frappe.get_doc({
        "doctype": "Visitor Log",
        "resident": permit.flat_number,
        "entry_type": "Service Staff",
        "visitor_name": f"{wp.worker_name} ({permit.contractor_name})",
        "passcode": wp.passcode,
        "expected_date": cur_date,
        "status": "Entered",
        "in_time": now_datetime(),
        "purpose": "Service",
    })
    log.insert(ignore_permissions=True)
    if visitor_photo_data:
        _attach_visitor_photo_from_data_url(log, visitor_photo_data)
    frappe.db.commit()

    return {
        "status": "success",
        "name": log.name,
        "message": _("Worker {0} checked in for Flat {1}.").format(wp.worker_name, permit.flat_number),
    }
