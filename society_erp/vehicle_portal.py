import frappe
from frappe.utils import flt
from society_erp.resident_portal import get_verified_owner_records
from society_erp.api.utils import portal_api

@frappe.whitelist()
@portal_api
def get_vehicles(for_user=None):
    """List vehicles associated with the logged-in owner's verified flats with summary text."""

    owners = get_verified_owner_records(user_override=for_user)
    owner_names = [o.name for o in owners]
    flats = sorted({o.flat for o in owners if o.flat})

    if not flats:
        return {"vehicles": [], "count": 0, "summary_text": "No registered flats found."}

    vehicles = frappe.get_all(
        "Resident Vehicle",
        filters={
            "flat": ["in", flats],
            "owner_reference": ["in", owner_names],
        },
        fields=[
            "name",
            "flat",
            "vehicle_type",
            "registration_number",
            "registered_owner_name",
            "relationship_to_resident",
            "family_member_reference",
            "make",
            "model",
            "color",
            "is_electric",
            "active",
            "approval_status",
            "sticker_handed_over",
            "sticker_handed_over_date",
            "sticker_handed_over_by",
            "parking_slot",
            "payment_reference_no",
            "payment_date",
            "payment_amount",
            "sales_invoice",
            "payment_entry",
            "remarks",
            "rc_copy",
            "noc",
        ],
        order_by="creation desc",
        limit_page_length=100,
    )

    lines = []
    for v in vehicles:
        ev = "⚡ EV" if v.is_electric else ""
        slot = f"Slot: {v.parking_slot}" if v.parking_slot else "No Dedicated Slot"
        lines.append(
            f"• 🚗 *{v.vehicle_type}*: `{v.registration_number}` {ev}\n"
            f"  {v.make or ''} {v.model or ''} ({v.color or ''})\n"
            f"  Owner: {v.registered_owner_name} ({v.relationship_to_resident})\n"
            f"  Status: `{v.approval_status}` | {slot}"
        )

    summary_text = "\n\n".join(lines) if lines else "No registered vehicles on record for your flat."

    return {
        "vehicles": vehicles,
        "count": len(vehicles),
        "summary_text": summary_text
    }



@frappe.whitelist()
@portal_api
def get_vehicle_form_options(vehicle_type=None, make=None, for_user=None):
    """Return makes for a vehicle type and models for a selected make."""

    get_verified_owner_records(user_override=for_user)

    vehicle_types = ["Car", "Bike"]

    if vehicle_type and vehicle_type not in vehicle_types:
        frappe.throw("Invalid vehicle type.")

    makes = []
    models = []

    if vehicle_type:
        makes = frappe.get_all(
            "Resident Vehicle Make",
            filters={"vehicle_type": vehicle_type},
            fields=["name", "make_name"],
            order_by="make_name asc",
            limit_page_length=500,
        )

    if make:
        make_doc = frappe.db.get_value(
            "Resident Vehicle Make",
            make,
            ["name", "vehicle_type"],
            as_dict=True,
        )

        if not make_doc:
            frappe.throw("Invalid vehicle make.")

        if vehicle_type and make_doc.vehicle_type != vehicle_type:
            frappe.throw("The selected make does not match the vehicle type.")

        models = frappe.get_all(
            "Resident Vehicle Model",
            filters={"make": make},
            fields=["name", "model_name"],
            order_by="model_name asc",
            limit_page_length=1000,
        )

    return {
        "vehicle_types": vehicle_types,
        "makes": makes,
        "models": models,
        "colors": [
            "White", "Silver", "Grey", "Black", "Red", "Blue",
            "Brown", "Beige", "Maroon", "Green", "Yellow",
            "Orange", "Other",
        ],
        "relationships": [
            "Self",
            "Family(Residing)",
            "Extended Family",
            "Company / Employer Lease",
            "Rented / Subscription",
        ],
    }




@frappe.whitelist()
@portal_api
def register_vehicle(
    flat,
    vehicle_type,
    registration_number,
    registered_owner_name,
    relationship_to_resident,
    family_member_reference=None,
    rc_copy=None,
    noc=None,
    make=None,
    model=None,
    color=None,
    is_electric=0,
    remarks=None,
    payment_reference_no=None,
    payment_date=None,
    for_user=None,
):
    """Register a vehicle with required documents and flat-specific parking."""

    owners = get_verified_owner_records(user_override=for_user)
    owner = next((o for o in owners if o.flat == flat), None)

    if not owner:
        frappe.throw(
            "You are not authorised to register a vehicle for this flat.",
            frappe.PermissionError,
        )

    vehicle_type = (vehicle_type or "").strip()
    registration_number = (registration_number or "").strip().upper()
    registered_owner_name = (registered_owner_name or "").strip()
    relationship_to_resident = (relationship_to_resident or "").strip()

    if vehicle_type not in ("Car", "Bike"):
        frappe.throw("Select a valid vehicle type.")

    vehicle_limits = {"Car": 1, "Bike": 2}
    existing_count = frappe.db.sql(
        """
        SELECT COUNT(*) AS total
        FROM `tabResident Vehicle`
        WHERE flat = %s
          AND vehicle_type = %s
          AND IFNULL(approval_status, '') != 'Rejected'
        """,
        (owner.flat, vehicle_type),
        as_dict=True,
    )[0].total

    limit = vehicle_limits[vehicle_type]
    if existing_count >= limit:
        frappe.throw(
            f"This flat has reached its limit of {limit} "
            f"{'car' if vehicle_type == 'Car' else 'bikes'}. "
            "Please contact the association office if an existing "
            "registration needs correction."
        )

    if not registration_number or not registered_owner_name:
        frappe.throw("Registration number and registered owner name are required.")

    valid_relationships = (
        "Self",
        "Family(Residing)",
        "Extended Family",
        "Company / Employer Lease",
        "Rented / Subscription",
    )
    if relationship_to_resident not in valid_relationships:
        frappe.throw("Select a valid relationship to the resident.")

    if relationship_to_resident == "Family(Residing)":
        if not family_member_reference:
            frappe.throw("Please select the residing Family Member (add them under Family Members first if not listed).")
        fam = frappe.db.get_value(
            "Family Members",
            family_member_reference,
            ["name", "parent_flat", "member_name", "registration_status", "status"],
            as_dict=True,
        )
        if not fam or fam.parent_flat != owner.flat:
            frappe.throw("Selected Family Member does not belong to this flat.")
        if fam.registration_status == "Rejected" or fam.status == "Inactive":
            frappe.throw("Selected Family Member is inactive or rejected. Please add an active Family Member.")
        if not registered_owner_name:
            registered_owner_name = fam.member_name
    else:
        family_member_reference = None

    if frappe.db.exists(
        "Resident Vehicle", {"registration_number": registration_number}
    ):
        frappe.throw(
            "This vehicle registration number is already recorded. "
            "Please contact the association office if it needs correction."
        )

    # RC is mandatory for every vehicle.
    if not rc_copy:
        frappe.throw("Please upload the vehicle RC copy.")

    # NOC is required when the vehicle is not owned by the resident
    # or a family member residing in the flat.
    noc_required = relationship_to_resident not in (
        "Self",
        "Family(Residing)",
    )
    if noc_required and not noc:
        frappe.throw(
            "Please upload the owner's NOC for this vehicle."
        )

    # Only accept private files uploaded by the current user.
    def validate_uploaded_file(file_url, label):
        if not file_url:
            return

        file_record = frappe.db.get_value(
            "File",
            {
                "file_url": file_url,
                "owner": frappe.session.user,
                "is_private": 1,
            },
            ["name", "file_url"],
            as_dict=True,
        )
        if not file_record:
            frappe.throw(
                f"The uploaded {label} could not be verified. "
                "Please upload it again."
            )

    validate_uploaded_file(rc_copy, "RC copy")
    if noc_required:
        validate_uploaded_file(noc, "NOC")

    # Validate make against vehicle type.
    if make:
        make_doc = frappe.db.get_value(
            "Resident Vehicle Make",
            make,
            ["name", "vehicle_type"],
            as_dict=True,
        )
        if not make_doc or make_doc.vehicle_type != vehicle_type:
            frappe.throw("The selected make does not match the vehicle type.")

    # Validate model against make.
    if model:
        model_doc = frappe.db.get_value(
            "Resident Vehicle Model",
            model,
            ["name", "make"],
            as_dict=True,
        )
        if not model_doc or not make or model_doc.make != make:
            frappe.throw("The selected model does not belong to the selected make.")

    valid_colors = (
        "White", "Silver", "Grey", "Black", "Red", "Blue",
        "Brown", "Beige", "Maroon", "Green", "Yellow",
        "Orange", "Other",
    )
    if color and color not in valid_colors:
        frappe.throw("Select a valid vehicle colour.")

    # Automatically link the flat's designated car slot.
    # Do not alter the existing parking slot's occupancy status.
# Automatically link the flat's designated car slot.
    # Do not alter the existing parking slot's occupancy status.
    parking_slot = None
    if vehicle_type == "Car":
        slots = frappe.get_all(
            "Parking Slot",
            filters={
                "owned_by": owner.flat,
                "slot_type": "Car",
            },
            fields=["name"],
            limit_page_length=3,
        )

        if len(slots) > 1:
            frappe.throw(
                "Multiple designated car parking slots found for this flat. "
                "Please contact the association office to clarify your allocation."
            )
        elif len(slots) == 1:
            parking_slot = slots[0].name
        else:
            # Fallback to Open Parking if no reserved slot is owned
            parking_slot = ""
            open_parking_msg = "Assigned to Open Parking (Unreserved)"
            remarks = open_parking_msg if not remarks else f"{remarks} - {open_parking_msg}"
    payments_enabled = bool(int(frappe.db.get_single_value("Society ERP Settings", "enable_application_payments") or 0))
    clean_utr = (payment_reference_no or "").strip()
    if payments_enabled:
        if not clean_utr:
            frappe.throw("UPI Transaction ID / UTR (or last 5 digits) is mandatory for vehicle sticker registration.")
        if len(clean_utr) < 5:
            frappe.throw("Please enter at least the last 5 digits of your UPI Transaction ID / UTR.")
    elif clean_utr and len(clean_utr) < 5:
        frappe.throw("Please enter at least the last 5 digits of your UPI Transaction ID / UTR.")

    fee_amount = flt(frappe.db.get_single_value("Society ERP Settings", "vehicle_sticker_fee") or 50.0) if (payments_enabled or clean_utr) else 0.0

    doc = frappe.get_doc({
        "doctype": "Resident Vehicle",
        "flat": owner.flat,
        "owner_reference": owner.name if owner.resident_type == "Owner" else None,
        "tenant_reference": owner.name if owner.resident_type == "Tenant" else None,
        "family_member_reference": family_member_reference if relationship_to_resident == "Family(Residing)" else None,
        "belongs_to": owner.resident_type,
        "vehicle_type": vehicle_type,
        "registration_number": registration_number,
        "registered_owner_name": registered_owner_name,
        "relationship_to_resident": relationship_to_resident,
        "make": make or None,
        "model": model or None,
        "color": color or None,
        "is_electric": (
            1 if str(is_electric).lower() in ("1", "true", "yes") else 0
        ),
        "remarks": remarks or None,
        "rc_copy": rc_copy,
        "noc": noc if noc_required else None,
        "parking_slot": parking_slot,
        "payment_reference_no": clean_utr or None,
        "payment_date": (payment_date or frappe.utils.today()) if clean_utr else None,
        "payment_amount": fee_amount,
        "active": 0,
        "approval_status": "Pending",
    })

    doc.insert(ignore_permissions=True)

    # Attach the private uploaded files to the newly created vehicle.
    for file_url, fieldname in (
        (rc_copy, "rc_copy"),
        (noc if noc_required else None, "noc"),
    ):
        if file_url:
            frappe.db.set_value(
                "File",
                {"file_url": file_url, "owner": frappe.session.user},
                {
                    "attached_to_doctype": "Resident Vehicle",
                    "attached_to_name": doc.name,
                    "attached_to_field": fieldname,
                },
            )

    return {
        "name": doc.name,
        "approval_status": doc.approval_status,
        "parking_slot": parking_slot,
    }

# Add this to: society_erp/api/resident_portal.py

@frappe.whitelist()
def reallocate_parking_slot(slot_id, old_alloc_name, new_type, occupant, start_date, end_date=None):
    """Closes the old allocation and creates a new one to preserve history."""
    user = frappe.session.user
    # Ensure the user actually owns the flat/slot
    owner_flat = frappe.db.get_value("Owners", {"linked_user": user, "active": 1}, "flat")
    if not owner_flat:
        frappe.throw("Access Denied.")
        
    # 1. Close Old Allocation
    if old_alloc_name and old_alloc_name != "NONE":
        frappe.db.set_value("Parking Allocation", old_alloc_name, {
            "end_date": start_date,
            "status": "Expired"
        })

    # 2. Create New Allocation
    new_alloc = frappe.get_doc({
        "doctype": "Parking Allocation",
        "parking_slot": slot_id,
        "occupied_by": occupant.strip().upper(),
        "allocation_type": new_type,
        "start_date": start_date,
        "end_date": end_date or None,
        "status": "Active"
    })
    
    new_alloc.insert(ignore_permissions=True)
    return True

@frappe.whitelist()
def get_parking_history(slot_id):
    """Fetches the ledger of past and current allocations for a slot."""
    return frappe.get_all(
        "Parking Allocation",
        filters={"parking_slot": slot_id},
        fields=["name", "allocation_type", "occupied_by", "start_date", "end_date", "status"],
        order_by="start_date desc"
    )

# Add this to: society_erp/api/resident_portal.py

@frappe.whitelist()
@portal_api
def delete_pending_vehicle(vehicle_id):
    """Deletes a vehicle record ONLY if it belongs to the active user AND is still Pending."""
    user = frappe.session.user
    owner = frappe.db.get_value("Owners", {"linked_user": user, "active": 1}, ["name", "flat"], as_dict=True)
    
    if not owner:
        frappe.throw("Access Denied.")

    vehicle = frappe.db.get_value(
        "Resident Vehicle", 
        {"name": vehicle_id, "flat": owner.flat}, 
        ["name", "approval_status", "parking_slot"], 
        as_dict=True
    )

    if not vehicle:
        frappe.throw("Vehicle not found or you do not have permission to delete it.")

    if vehicle.approval_status != "Pending":
        frappe.throw("Only vehicles pending approval can be deleted. Please contact the Estate Office to disable an approved vehicle.")

    # Execute deletion
    frappe.delete_doc("Resident Vehicle", vehicle.name, ignore_permissions=True)
    return True


@frappe.whitelist()
@portal_api
def disable_active_vehicle(vehicle_id):
    """Deactivates an approved vehicle by changing its status to Inactive."""
    user = frappe.session.user
    owner = frappe.db.get_value("Owners", {"linked_user": user, "active": 1}, ["name", "flat"], as_dict=True)

    if not owner:
        frappe.throw("Access Denied.")

    vehicle = frappe.db.get_value(
        "Resident Vehicle",
        {"name": vehicle_id, "flat": owner.flat},
        ["name", "approval_status"],
        as_dict=True
    )

    if not vehicle:
        frappe.throw("Vehicle not found or you do not have permission to modify it.")

    if vehicle.approval_status != "Approved":
        frappe.throw("Only approved vehicles can be deactivated.")

    # Update the status field directly
    frappe.db.set_value("Resident Vehicle", vehicle.name, "approval_status", "Inactive")
    return True


@frappe.whitelist()
@portal_api
def resubmit_rejected_vehicle(
    vehicle_id,
    vehicle_type,
    registration_number,
    registered_owner_name,
    relationship_to_resident,
    family_member_reference=None,
    rc_copy=None,
    noc=None,
    make=None,
    model=None,
    color=None,
    is_electric=0,
    remarks=None,
    payment_reference_no=None,
    payment_date=None,
    for_user=None,
):
    """Update a rejected Resident Vehicle application with missing info and resubmit for approval."""
    owners = get_verified_owner_records(user_override=for_user)
    flats = {o.flat for o in owners if o.flat}

    doc = frappe.get_doc("Resident Vehicle", vehicle_id)
    if doc.flat not in flats:
        frappe.throw("You are not authorised to edit this vehicle registration.", frappe.PermissionError)

    if doc.approval_status != "Rejected":
        frappe.throw("Only Rejected vehicle applications can be edited and resubmitted.")

    vehicle_type = (vehicle_type or "").strip()
    registration_number = (registration_number or "").strip().upper()
    registered_owner_name = (registered_owner_name or "").strip()
    relationship_to_resident = (relationship_to_resident or "").strip()

    if vehicle_type not in ("Car", "Bike"):
        frappe.throw("Select a valid vehicle type.")
    if not registration_number or not registered_owner_name:
        frappe.throw("Registration number and registered owner name are required.")

    valid_relationships = (
        "Self",
        "Family(Residing)",
        "Extended Family",
        "Company / Employer Lease",
        "Rented / Subscription",
    )
    if relationship_to_resident not in valid_relationships:
        frappe.throw("Select a valid relationship to the resident.")

    if relationship_to_resident == "Family(Residing)":
        if not family_member_reference:
            frappe.throw("Please select the residing Family Member (add them under Family Members first if not listed).")
        fam = frappe.db.get_value(
            "Family Members",
            family_member_reference,
            ["name", "parent_flat", "member_name", "registration_status", "status"],
            as_dict=True,
        )
        if not fam or fam.parent_flat != doc.flat:
            frappe.throw("Selected Family Member does not belong to this flat.")
        if fam.registration_status == "Rejected" or fam.status == "Inactive":
            frappe.throw("Selected Family Member is inactive or rejected. Please add an active Family Member.")
        if not registered_owner_name:
            registered_owner_name = fam.member_name
    else:
        family_member_reference = None

    dup = frappe.db.get_value(
        "Resident Vehicle",
        {"registration_number": registration_number, "name": ("!=", doc.name)},
        "name",
    )
    if dup:
        frappe.throw("Another vehicle registration already uses this registration number.")

    vehicle_limits = {"Car": 1, "Bike": 2}
    existing_count = frappe.db.sql(
        """
        SELECT COUNT(*) AS total
        FROM `tabResident Vehicle`
        WHERE flat = %s
          AND vehicle_type = %s
          AND name != %s
          AND IFNULL(approval_status, '') IN ('Pending', 'Approved')
        """,
        (doc.flat, vehicle_type, doc.name),
        as_dict=True,
    )[0].total
    if existing_count >= vehicle_limits[vehicle_type]:
        frappe.throw(f"This flat has already reached its active/pending limit for {vehicle_type}s.")

    def validate_uploaded_file(file_url, label):
        if not file_url:
            return
        file_record = frappe.db.get_value(
            "File",
            {"file_url": file_url, "owner": frappe.session.user, "is_private": 1},
            ["name", "file_url"],
            as_dict=True,
        )
        if not file_record:
            frappe.throw(f"The uploaded {label} could not be verified. Please upload it again.")

    final_rc = (rc_copy or "").strip() or (doc.rc_copy or "")
    if not final_rc:
        frappe.throw("Please upload the vehicle RC copy.")
    if rc_copy and rc_copy != doc.rc_copy:
        validate_uploaded_file(rc_copy, "RC copy")

    noc_required = relationship_to_resident not in ("Self", "Family(Residing)")
    final_noc = (noc or "").strip() or (doc.noc or "")
    if noc_required and not final_noc:
        frappe.throw("Please upload the owner's NOC for this vehicle.")
    if noc_required and noc and noc != doc.noc:
        validate_uploaded_file(noc, "NOC")

    if make:
        make_doc = frappe.db.get_value("Resident Vehicle Make", make, ["name", "vehicle_type"], as_dict=True)
        if not make_doc or make_doc.vehicle_type != vehicle_type:
            frappe.throw("The selected make does not match the vehicle type.")
    if model:
        model_doc = frappe.db.get_value("Resident Vehicle Model", model, ["name", "make"], as_dict=True)
        if not model_doc or not make or model_doc.make != make:
            frappe.throw("The selected model does not belong to the selected make.")

    payments_enabled = bool(int(frappe.db.get_single_value("Society ERP Settings", "enable_application_payments") or 0))
    clean_utr = (payment_reference_no or "").strip()
    if payments_enabled and (not clean_utr or len(clean_utr) < 5):
        frappe.throw("Please enter at least the last 5 digits of your UPI Transaction ID / UTR.")
    elif clean_utr and len(clean_utr) < 5:
        frappe.throw("Please enter at least the last 5 digits of your UPI Transaction ID / UTR.")

    parking_slot = doc.parking_slot
    if vehicle_type == "Car" and not parking_slot:
        slots = frappe.get_all("Parking Slot", filters={"owned_by": doc.flat, "slot_type": "Car"}, fields=["name"], limit_page_length=2)
        if len(slots) == 1:
            parking_slot = slots[0].name
    elif vehicle_type == "Bike":
        parking_slot = None

    doc.vehicle_type = vehicle_type
    doc.registration_number = registration_number
    doc.registered_owner_name = registered_owner_name
    doc.relationship_to_resident = relationship_to_resident
    doc.family_member_reference = family_member_reference if relationship_to_resident == "Family(Residing)" else None
    doc.make = make or None
    doc.model = model or None
    doc.color = color or None
    doc.is_electric = 1 if str(is_electric).lower() in ("1", "true", "yes") else 0
    doc.rc_copy = final_rc
    doc.noc = final_noc if noc_required else None
    doc.parking_slot = parking_slot
    if clean_utr:
        doc.payment_reference_no = clean_utr
        doc.payment_date = payment_date or doc.payment_date or frappe.utils.today()
        if not doc.payment_amount:
            doc.payment_amount = flt(frappe.db.get_single_value("Society ERP Settings", "vehicle_sticker_fee") or 50.0)
    doc.approval_status = "Pending"
    doc.active = 0
    resub_note = f"[{frappe.utils.today()}] Resident resubmitted application"
    if remarks and remarks.strip():
        resub_note += f": {remarks.strip()}"
    doc.remarks = f"{doc.remarks or ''}\n{resub_note}".strip()

    doc.save(ignore_permissions=True)

    for file_url, fieldname in ((rc_copy, "rc_copy"), (noc if noc_required else None, "noc")):
        if file_url:
            frappe.db.set_value(
                "File",
                {"file_url": file_url, "owner": frappe.session.user},
                {
                    "attached_to_doctype": "Resident Vehicle",
                    "attached_to_name": doc.name,
                    "attached_to_field": fieldname,
                },
            )

    frappe.db.commit()
    return {"name": doc.name, "approval_status": doc.approval_status}


def send_vehicle_approval_email(doc):
    """Send an email to the resident on Vehicle Sticker approval asking them to collect the sticker from the AoA office."""
    from frappe.utils import escape_html, get_url, validate_email_address

    recipient = ""
    resident_name = doc.registered_owner_name or doc.flat

    if doc.get("tenant_reference"):
        t_rec = frappe.db.get_value(
            "Tenants",
            doc.tenant_reference,
            ["tenant_name", "email", "linked_user"],
            as_dict=True,
        )
        if t_rec:
            resident_name = t_rec.get("tenant_name") or resident_name
            recipient = (t_rec.get("email") or t_rec.get("linked_user") or "").strip()

    if not recipient and doc.get("owner_reference"):
        o_rec = frappe.db.get_value(
            "Owners",
            doc.owner_reference,
            ["owner_name", "email", "linked_user"],
            as_dict=True,
        )
        if o_rec:
            resident_name = o_rec.get("owner_name") or resident_name
            recipient = (o_rec.get("email") or o_rec.get("linked_user") or "").strip()

    if not recipient and doc.flat:
        o_rec = frappe.db.get_value(
            "Owners",
            {"flat": doc.flat, "active": 1},
            ["owner_name", "email", "linked_user"],
            as_dict=True,
        )
        if o_rec:
            resident_name = o_rec.get("owner_name") or resident_name
            recipient = (o_rec.get("email") or o_rec.get("linked_user") or "").strip()

    if not recipient and doc.owner and not doc.owner.startswith("bot_user@") and doc.owner != "Administrator":
        recipient = doc.owner.strip()

    recipient = validate_email_address(recipient, throw=False) if recipient else ""
    if not recipient:
        frappe.log_error(
            title="Vehicle Sticker Approval Email Skipped",
            message=f"No valid resident email found for Flat {doc.flat} (Vehicle {doc.name}).",
        )
        return False

    allotted_parking = "-"
    if doc.vehicle_type == "Car":
        allotted_parking = doc.get("parking_slot") or frappe.db.get_value(
            "Parking Slot", {"owned_by": doc.flat, "slot_type": "Car"}, "name"
        ) or "Open Parking"

    portal_url = get_url("/resident/vehicles")
    subject = f"Vehicle Sticker Approved — {doc.registration_number} (Flat {doc.flat}) — Ready for Collection"
    message = f"""
    <div style="font-family: Arial, Helvetica, sans-serif; max-width: 640px; margin: 0 auto; color: #222; font-size: 14px;">
        <div style="background: #1a237e; color: #fff; padding: 14px 18px; border-radius: 6px 6px 0 0;">
            <div style="font-size: 15px; font-weight: bold;">AOA, Kendriya Vihar Phase &ndash; III</div>
            <div style="font-size: 13px; opacity: 0.9;">Vehicle Sticker Application Approved</div>
        </div>
        <div style="border: 1px solid #ddd; border-top: none; padding: 18px; border-radius: 0 0 6px 6px;">
            <p>Dear <strong>{escape_html(resident_name)}</strong>,</p>
            <p>Your vehicle sticker application has been <strong>approved</strong> by the AoA Managing Committee. Please collect your physical vehicle sticker from the <strong>AoA Estate Office</strong>.</p>
            <table style="width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 13px;">
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold; width: 40%;">Flat No.</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;"><strong>{escape_html(doc.flat)}</strong></td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold;">Vehicle Registration No.</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;"><strong>{escape_html(doc.registration_number)}</strong></td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold;">Vehicle Type &amp; Model</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;">{escape_html(doc.vehicle_type)} &bull; {escape_html(doc.make or '')} {escape_html(doc.model or '')} ({escape_html(doc.color or '-')})</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold;">Registered Owner</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;">{escape_html(doc.registered_owner_name or '-')}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold;">Allotted Parking</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;">{escape_html(allotted_parking)}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold;">UPI Payment Ref</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;">{escape_html(doc.get('payment_reference_no') or '-')}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #ddd; background: #f8f9fa; font-weight: bold;">Sticker Status</td>
                    <td style="padding: 8px 10px; border: 1px solid #ddd;"><strong style="color: #e65100;">Approved &mdash; Please collect from AoA Office</strong></td>
                </tr>
            </table>
            <p style="font-size: 13px; color: #444;">
                You can view your vehicle status in the Resident Portal:
                <a href="{portal_url}" style="color: #1565c0; font-weight: bold;">My Vehicles &amp; Parking</a>
            </p>
        </div>
    </div>
    """

    try:
        frappe.sendmail(
            recipients=[recipient],
            subject=subject,
            message=message,
            reference_doctype="Resident Vehicle",
            reference_name=doc.name,
            now=True,
        )
        return True
    except Exception as e:
        frappe.log_error(
            title="Vehicle Sticker Approval Email Error",
            message=f"Failed to send approval email for {doc.name} to {recipient}: {str(e)}",
        )
        return False
