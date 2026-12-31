import random
import re
import frappe
from frappe import _


def get_context(context):
    context.is_standalone = bool(frappe.form_dict.get("standalone"))
    if context.is_standalone:
        context.no_header = True
        context.no_sidebar = True

    # Require login
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login"
        raise frappe.Redirect

    user = frappe.session.user
    user_email = user.strip().lower()

    # 1. Check whether the logged-in user is an active tenant.
    tenant = frappe.db.get_value(
        "Tenants",
        {"email": user_email, "active": 1},
        [
            "name",
            "flat",
            "tenant_name",
            "mobile_no",
            "email",
            "is_email_verified",
            "is_mobile_verified",
        ],
        as_dict=True,
    )

    owner = None

    # 2. If not a tenant, identify the active owner.
    if not tenant:
        owner = frappe.db.get_value(
            "Owners",
            {"linked_user": user, "active": 1},
            [
                "name",
                "flat",
                "owner_name",
                "mobile_no",
                "email",
                "is_email_verified",
                "is_mobile_verified",
            ],
            as_dict=True,
        )

        # Support owner accounts linked by email instead.
        if not owner:
            owner = frappe.db.get_value(
                "Owners",
                {"email": user_email, "active": 1},
                [
                    "name",
                    "flat",
                    "owner_name",
                    "mobile_no",
                    "email",
                    "is_email_verified",
                    "is_mobile_verified",
                ],
                as_dict=True,
            )

    resident = tenant or owner

    if not resident or not resident.flat:
        context.not_a_resident = True
        return context

    # 3. Set the resident's flat and identity.
    flat_id = resident.flat

    context.not_a_resident = False
    context.flat_number = flat_id
    context.resident_type = "Tenant" if tenant else "Owner"
    context.resident_name = (
        tenant.tenant_name if tenant else owner.owner_name
    )
    context.resident_email = user_email
    context.resident_mobile = (
        resident.mobile_no
        or frappe.db.get_value("User", user, "mobile_no")
        or ""
    )
    context.is_tenant = bool(tenant)
    context.is_owner = bool(owner)
    context.is_email_verified = bool(resident.get("is_email_verified"))
    context.is_mobile_verified = bool(resident.get("is_mobile_verified"))

    # Fetch bot handles from Society ERP Settings
    bot_settings = frappe.db.get_value(
        "Society ERP Settings",
        None,
        ["whatsapp_bot_number", "telegram_bot_username"],
        as_dict=True,
    ) or {}
    context.whatsapp_bot_number = (bot_settings.get("whatsapp_bot_number") or "17374243710").replace("+", "").replace(" ", "").replace("-", "")
    context.telegram_bot_username = (bot_settings.get("telegram_bot_username") or "kvciii_bot").lstrip("@")

    # 4. Fetch registered owner details for this flat.
    owner_details = frappe.db.get_value(
        "Owners",
        {"flat": flat_id, "active": 1},
        ["owner_name", "mobile_no", "email"],
        as_dict=True,
    )

    context.owner_details = owner_details or frappe._dict({
        "owner_name": "Not available",
        "mobile_no": None,
        "email": None,
    })

    # 5. Fetch permanent flat details.
    context.flat_details = {}

    if frappe.db.exists("Customer", flat_id):
        flat_doc = frappe.get_doc("Customer", flat_id)

        context.flat_details = {
            "block": flat_doc.get("custom_block"),
            "uds": flat_doc.get("custom_uds"),
            "eb_service_no": (
                flat_doc.get("eb_service_no")
                or flat_doc.get("custom_eb_service_no")
            ),
            "property_tax_no": (
                flat_doc.get("property_tax_no")
                or flat_doc.get("custom_property_tax_no")
            ),
            "corpus_fund": flat_doc.get(
                "corpus_fund_contribution"
            ),
        }

    # 6. Fetch live financial standing for the logged-in owner/flat:
    # A. Actual Corpus Fund Contribution from GL Entry (credits minus debits)
    #    booked against Customer party ID and Corpus Fund account
    from frappe.utils import flt, fmt_money

    company = (
        frappe.db.get_single_value("Global Defaults", "default_company")
        or frappe.db.get_value("Company", {}, "name")
    )
    currency = (
        frappe.db.get_value("Company", company, "default_currency")
        or frappe.db.get_default("currency")
        or "INR"
    )

    corpus_gl_entries = frappe.get_all(
        "GL Entry",
        filters={
            "party_type": "Customer",
            "party": flat_id,
            "account": ["like", "Corpus Fund%"],
            "is_cancelled": 0,
        },
        fields=["debit", "credit"],
    )
    corpus_contribution = sum(
        flt(e.credit) - flt(e.debit) for e in corpus_gl_entries
    )

    # B. Current Outstanding Dues from unpaid Sales Invoices linked to this flat/customer
    unpaid_invoices = frappe.get_all(
        "Sales Invoice",
        filters={
            "customer": flat_id,
            "docstatus": 1,
        },
        fields=["outstanding_amount"],
    )
    current_dues = sum(flt(inv.outstanding_amount) for inv in unpaid_invoices)

    context.currency = currency
    context.corpus_contribution = corpus_contribution
    context.formatted_corpus_contribution = fmt_money(corpus_contribution, currency=currency)
    context.current_dues = current_dues
    context.formatted_current_dues = fmt_money(current_dues, currency=currency)

    return context


def _validate_mobile_number(mobile):
    """
    Validates phone format.
    Accepts 10-digit Indian numbers with optional country prefix (+91 or 91).
    """
    if not mobile or not isinstance(mobile, str):
        frappe.throw(_("Please provide a valid mobile number."))
    cleaned = re.sub(r"[\s\-\(\)\+]", "", mobile.strip())
    if not cleaned.isdigit():
        frappe.throw(_("Mobile number must contain only numeric digits."))
    if len(cleaned) == 10:
        if cleaned[0] not in "6789":
            frappe.throw(_("Mobile number should start with 6, 7, 8, or 9."))
        return cleaned
    elif len(cleaned) == 12 and cleaned.startswith("91"):
        if cleaned[2] not in "6789":
            frappe.throw(_("Mobile number should start with 6, 7, 8, or 9."))
        return cleaned
    else:
        frappe.throw(_("Please enter a valid 10-digit mobile number."))


@frappe.whitelist()
def send_mobile_update_otp(new_mobile):
    """
    Validates new mobile, generates a 6-digit OTP, caches it for 10 minutes,
    and returns bot deep-link details (WhatsApp and Telegram) for resident-initiated verification,
    while also emailing the OTP as fallback.
    """
    if frappe.session.user == "Guest":
        frappe.throw(_("Please log in to update your mobile number."), frappe.PermissionError)

    user = frappe.session.user
    valid_mobile = _validate_mobile_number(new_mobile)

    # Check if this mobile number is already registered to another user account
    existing_user = frappe.db.get_value("User", {"mobile_no": valid_mobile, "name": ["!=", user]}, "name")
    if existing_user:
        frappe.throw(_("Mobile number {0} is already registered to another user account ({1}).").format(valid_mobile, existing_user))

    # Generate cryptographically strong 6-digit numeric OTP
    import secrets
    otp = f"{secrets.randbelow(1000000):06d}"

    # Cache OTP for 10 minutes (600 seconds)
    cache_key = f"mobile_update_otp:{user}"
    frappe.cache().set_value(
        cache_key,
        {"otp": str(otp), "new_mobile": valid_mobile},
        expires_in_sec=600,
    )
    frappe.cache().delete_value(f"mobile_update_otp_attempts:{user}")
    # Also index by new_mobile for incoming WhatsApp bot message
    clean_10 = valid_mobile[-10:]
    frappe.cache().set_value(
        f"mobile_verify_link:{clean_10}",
        {"user": user, "otp": str(otp), "new_mobile": valid_mobile},
        expires_in_sec=600,
    )

    # Format email message
    subject = _("Your Mobile Number Update OTP - KVC3 AoA Portal")
    message = f"""
    <div style="font-family: Arial, sans-serif; font-size: 14px; color: #333; line-height: 1.6;">
        <h2 style="color: #173d5b; margin-top: 0;">Mobile Number Update Request</h2>
        <p>Dear Resident,</p>
        <p>We received a request to update your registered mobile number on the Kendriya Vihar Chennai Phase III Resident Portal to <strong>{valid_mobile}</strong>.</p>
        <p>Your one-time authorization code (OTP) is:</p>
        <div style="margin: 20px 0; padding: 15px; background: #f1f5f9; border-radius: 8px; text-align: center;">
            <span style="font-size: 32px; font-weight: bold; letter-spacing: 6px; color: #173d5b;">{otp}</span>
        </div>
        <p style="color: #64748b; font-size: 12px;">This OTP is valid for <strong>10 minutes</strong>. You can verify either by entering this code above, or by tapping the WhatsApp/Telegram verification button.</p>
        <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;" />
        <p style="color: #94a3b8; font-size: 11px;">Kendriya Vihar Chennai Phase III Apartment Owners’ Association</p>
    </div>
    """

    try:
        frappe.sendmail(
            recipients=[user],
            subject=subject,
            message=message,
            now=True,
        )
    except Exception as e:
        frappe.log_error(f"Failed to send mobile update OTP to {user}: {str(e)}", "Mobile Update OTP")

    # Fetch bot settings
    bot_settings = frappe.db.get_value(
        "Society ERP Settings",
        None,
        ["whatsapp_bot_number", "telegram_bot_username"],
        as_dict=True,
    ) or {}
    wa_num = (bot_settings.get("whatsapp_bot_number") or "17374243710").replace("+", "").replace(" ", "").replace("-", "")
    tg_user = (bot_settings.get("telegram_bot_username") or "kvciii_bot").lstrip("@")

    # Construct user-initiated WhatsApp link pre-filled with VERIFY message
    wa_msg = f"VERIFY {otp}"
    import urllib.parse
    wa_link = f"https://wa.me/{wa_num}?text={urllib.parse.quote(wa_msg)}"
    tg_link = f"https://t.me/{tg_user}?start={otp}"

    return {
        "status": "success",
        "message": _("Verification code generated. Send via WhatsApp / Telegram or enter the OTP received in your email."),
        "target_email": user,
        "new_mobile": valid_mobile,
        "otp": otp,
        "wa_link": wa_link,
        "tg_link": tg_link,
    }


@frappe.whitelist()
def verify_and_update_mobile(new_mobile, otp):
    """
    Verifies OTP from cache and updates mobile_no in User and Owner/Tenant doctypes.
    """
    if frappe.session.user == "Guest":
        frappe.throw(_("Please log in to update your mobile number."), frappe.PermissionError)

    user = frappe.session.user
    user_email = user.strip().lower()

    if not otp or not str(otp).strip():
        frappe.throw(_("Please enter the 6-digit OTP sent to your email."))

    cache_key = f"mobile_update_otp:{user}"
    cached_data = frappe.cache().get_value(cache_key)

    if not cached_data:
        frappe.throw(_("The OTP has expired or was not requested. Please request a new OTP."))

    import hmac
    attempts_key = f"mobile_update_otp_attempts:{user}"
    attempts = int(frappe.cache().get_value(attempts_key) or 0)
    if attempts >= 5:
        frappe.cache().delete_value(cache_key)
        frappe.throw(_("Too many failed attempts. Please request a new OTP."))

    expected_otp = str(cached_data.get("otp", "")).strip()
    cached_mobile = cached_data.get("new_mobile")

    if not hmac.compare_digest(str(otp).strip(), expected_otp):
        frappe.cache().set_value(attempts_key, attempts + 1, expires_in_sec=600)
        frappe.throw(_("Invalid OTP. Please check the code sent to your email and try again."))
    frappe.cache().delete_value(attempts_key)

    # Valid mobile to apply
    target_mobile = cached_mobile or _validate_mobile_number(new_mobile)

    # 1. Update User document
    if frappe.db.exists("User", user):
        try:
            frappe.db.set_value("User", user, "mobile_no", target_mobile)
        except Exception as e:
            frappe.log_error(f"Failed to update User mobile_no for {user}: {e}", "Mobile Update")

    # 2. Update linked Owners documents (Reset is_mobile_verified = 0 pending bot 1-click verification)
    owner_names = frappe.get_all(
        "Owners",
        filters={"active": 1},
        or_filters={"linked_user": user, "email": user_email},
        pluck="name",
    )
    for o_name in owner_names:
        frappe.db.set_value("Owners", o_name, {
            "mobile_no": target_mobile,
            "is_mobile_verified": 0,
            "mobile_verified_on": None,
        })

    # 3. Update linked Tenants documents if tenant (Reset is_mobile_verified = 0 pending bot 1-click verification)
    tenant_names = frappe.get_all(
        "Tenants",
        filters={"active": 1},
        or_filters={"linked_user": user, "email": user_email},
        pluck="name",
    )
    for t_name in tenant_names:
        frappe.db.set_value("Tenants", t_name, {
            "mobile_no": target_mobile,
            "is_mobile_verified": 0,
            "mobile_verified_on": None,
        })

    # Generate 1-click bot verification links for the updated mobile
    from society_erp.api.verification import get_verification_status
    v_info = get_verification_status(for_user=user_email)

    # Cleanup OTP from cache
    frappe.cache().delete_value(cache_key)

    frappe.db.commit()

    return {
        "status": "success",
        "message": _("Mobile number updated to {0}. Please complete 1-click verification via WhatsApp or Telegram bot to verify and activate it.").format(target_mobile),
        "mobile_no": target_mobile,
        "is_mobile_verified": False,
        "whatsapp_verification_link": v_info.get("whatsapp_verification_link", ""),
        "telegram_verification_link": v_info.get("telegram_verification_link", ""),
    }


@frappe.whitelist()
def send_email_update_otp(new_email):
    """
    Validates new email, generates a 6-digit OTP, caches it for 5 minutes,
    and sends an authorization code to the NEW email address (to verify ownership of the new email),
    while also sending a security notification to the CURRENT registered email.
    """
    if frappe.session.user == "Guest":
        frappe.throw(_("Please log in to update your email address."), frappe.PermissionError)

    user = frappe.session.user
    if not new_email or "@" not in new_email:
        frappe.throw(_("Please provide a valid email address."))

    valid_new_email = new_email.strip().lower()

    if valid_new_email == user.strip().lower():
        frappe.throw(_("The new email is the same as your current registered email."))

    # Generate cryptographically strong 6-digit OTP
    import secrets
    otp = f"{secrets.randbelow(1000000):06d}"

    # Cache OTP for 5 minutes (300 seconds)
    cache_key = f"email_update_otp:{user}"
    frappe.cache().set_value(
        cache_key,
        {"otp": str(otp), "new_email": valid_new_email},
        expires_in_sec=300,
    )
    frappe.cache().delete_value(f"email_update_otp_attempts:{user}")

    # Format email verification message to the NEW email
    subject = _("Verify Your New Email - KVC3 AoA Portal")
    message = f"""
    <div style="font-family: Arial, sans-serif; font-size: 14px; color: #333; line-height: 1.6;">
        <h2 style="color: #173d5b; margin-top: 0;">Email Verification Request</h2>
        <p>Dear Resident,</p>
        <p>You have requested to set this email address as your registered login email on the Kendriya Vihar Chennai Phase III Portal.</p>
        <p>Your one-time authorization code (OTP) is:</p>
        <div style="margin: 20px 0; padding: 15px; background: #f1f5f9; border-radius: 8px; text-align: center;">
            <span style="font-size: 32px; font-weight: bold; letter-spacing: 6px; color: #173d5b;">{otp}</span>
        </div>
        <p style="color: #64748b; font-size: 12px;">This code is valid for <strong>5 minutes</strong>. If you did not initiate this request, you can safely ignore this email.</p>
        <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;" />
        <p style="color: #94a3b8; font-size: 11px;">Kendriya Vihar Chennai Phase III Apartment Owners’ Association</p>
    </div>
    """

    try:
        frappe.sendmail(
            recipients=[valid_new_email],
            subject=subject,
            message=message,
            now=True,
        )
    except Exception as e:
        frappe.log_error(f"Failed to send email update OTP to {valid_new_email}: {str(e)}", "Email Update OTP")
        frappe.throw(_("Failed to deliver verification email. Please check the email address and try again."))

    # Also notify current email
    try:
        frappe.sendmail(
            recipients=[user],
            subject=_("Security Notice: Email Address Update Initiated"),
            message=f"<p>A request was made to update your portal login email to <b>{valid_new_email}</b>. If this wasn't you, please contact the AoA Office immediately.</p>",
            now=False,
        )
    except Exception:
        pass

    return {
        "status": "success",
        "message": _("A 6-digit OTP has been sent to your new email address ({0}).").format(valid_new_email),
        "target_email": valid_new_email,
    }


@frappe.whitelist()
def verify_and_update_email(new_email, otp):
    """
    Verifies OTP and re-points/updates User and Owners/Tenants records safely.
    """
    if frappe.session.user == "Guest":
        frappe.throw(_("Please log in to update your email address."), frappe.PermissionError)

    user = frappe.session.user
    user_email = user.strip().lower()

    if not otp or not str(otp).strip():
        frappe.throw(_("Please enter the 6-digit verification code."))

    cache_key = f"email_update_otp:{user}"
    cached_data = frappe.cache().get_value(cache_key)

    if not cached_data:
        frappe.throw(_("The OTP has expired or was not requested. Please request a new OTP."))

    import hmac
    attempts_key = f"email_update_otp_attempts:{user}"
    attempts = int(frappe.cache().get_value(attempts_key) or 0)
    if attempts >= 5:
        frappe.cache().delete_value(cache_key)
        frappe.throw(_("Too many failed attempts. Please request a new OTP."))

    expected_otp = str(cached_data.get("otp", "")).strip()
    target_email = (cached_data.get("new_email") or new_email or "").strip().lower()

    if not hmac.compare_digest(str(otp).strip(), expected_otp):
        frappe.cache().set_value(attempts_key, attempts + 1, expires_in_sec=300)
        frappe.throw(_("Invalid OTP. Please check the code sent to your new email and try again."))
    frappe.cache().delete_value(attempts_key)

    frappe.flags.allow_email_relink = True

    # 1. Update linked Owners documents
    owner_names = frappe.get_all(
        "Owners",
        filters={"active": 1},
        or_filters={"linked_user": user, "email": user_email},
        pluck="name",
    )
    for o_name in owner_names:
        o_doc = frappe.get_doc("Owners", o_name)
        o_doc.email = target_email
        o_doc.flags.allow_email_relink = True
        o_doc.save(ignore_permissions=True)

    # 2. Update linked Tenants documents if tenant
    tenant_names = frappe.get_all(
        "Tenants",
        filters={"active": 1},
        or_filters={"linked_user": user, "email": user_email},
        pluck="name",
    )
    for t_name in tenant_names:
        t_doc = frappe.get_doc("Tenants", t_name)
        t_doc.email = target_email
        t_doc.flags.allow_email_relink = True
        t_doc.save(ignore_permissions=True)

    # 3. Update Channel Identity if linked to old email
    channel_identities = frappe.get_all(
        "Channel Identity",
        filters={"resident_email": user_email},
        pluck="name"
    )
    for ci_name in channel_identities:
        frappe.db.set_value("Channel Identity", ci_name, "resident_email", target_email)

    # Cleanup OTP from cache
    frappe.cache().delete_value(cache_key)
    frappe.db.commit()

    return {
        "status": "success",
        "message": _("Email address updated successfully to {0}. Please log in with your new email in future.").format(target_email),
        "new_email": target_email,
    }


@frappe.whitelist(allow_guest=False)
def download_flat_details_pdf(flat=None):
    """
    Generates and downloads a clean, beautifully formatted PDF report of the
    flat property & ownership details (Flat No, Block, UDS, EB Service No,
    Property Tax No, Owner details, Corpus fund contribution, Parking slots).
    """
    from frappe.utils.pdf import get_pdf
    from frappe.utils import format_date, today, flt, fmt_money, get_url

    user = frappe.session.user
    user_email = (user or "").strip().lower()

    # Determine flat
    if not flat:
        # Check logged in user's flat
        tenant = frappe.db.get_value("Tenants", {"email": user_email, "active": 1}, "flat")
        owner = frappe.db.get_value("Owners", {"linked_user": user, "active": 1}, "flat") or frappe.db.get_value("Owners", {"email": user_email, "active": 1}, "flat")
        flat = tenant or owner

    if not flat:
        frappe.throw(_("Flat not identified for user."), frappe.PermissionError)

    # Permission check: ensure user is resident of this flat or committee/staff
    user_roles = frappe.get_roles(user)
    has_staff = any(r in user_roles for r in ["System Manager", "Accounts User", "Accounts Manager"])
    is_res = (
        frappe.db.exists("Tenants", {"email": user_email, "active": 1, "flat": flat})
        or frappe.db.exists("Owners", {"linked_user": user, "active": 1, "flat": flat})
        or frappe.db.exists("Owners", {"email": user_email, "active": 1, "flat": flat})
    )
    if not has_staff and not is_res:
        frappe.throw(_("Access Denied: You are not authorized to download details for this flat."), frappe.PermissionError)

    # Fetch flat customer record
    flat_doc = frappe.get_doc("Customer", flat) if frappe.db.exists("Customer", flat) else None
    block = flat_doc.get("custom_block") or "-" if flat_doc else "-"
    floor = flat_doc.get("custom_floor") if flat_doc and flat_doc.get("custom_floor") is not None else "-"
    cgewho_reg = flat_doc.get("custom_cgewho_reg_no") or "-" if flat_doc else "-"
    uds = flat_doc.get("custom_uds") or "0.00" if flat_doc else "0.00"
    eb_no = (flat_doc.get("custom_eb_service_no") or flat_doc.get("eb_service_no") or "-") if flat_doc else "-"
    tax_no = (flat_doc.get("custom_property_tax_no") or flat_doc.get("property_tax_no") or "-") if flat_doc else "-"

    # Fetch registered owner details
    profile_url = get_url("/resident/profile")
    owner_records = frappe.get_all(
        "Owners",
        filters={"flat": flat, "active": 1},
        fields=["owner_name", "mobile_no", "email", "registration_status"],
        order_by="creation asc"
    )
    primary_owner = owner_records[0] if owner_records else None

    # Fetch dedicated parking slots
    parking_slots = frappe.get_all(
        "Parking Slot",
        filters={"owned_by": flat},
        fields=["name", "slot_type"],
        order_by="name asc"
    )
    slots_str = ", ".join([f"{s.name} ({s.slot_type})" for s in parking_slots]) if parking_slots else "Open / Unreserved Parking"

    # Corpus fund & Dues
    corpus_gl = frappe.get_all(
        "GL Entry",
        filters={"party_type": "Customer", "party": flat, "account": ["like", "Corpus Fund%"], "is_cancelled": 0},
        fields=["debit", "credit"],
    )
    corpus_total = sum(flt(e.credit) - flt(e.debit) for e in corpus_gl)

    unpaid_inv = frappe.get_all("Sales Invoice", filters={"customer": flat, "docstatus": 1}, fields=["outstanding_amount"])
    outstanding_total = sum(flt(i.outstanding_amount) for i in unpaid_inv)

    society_name = "Kendriya Vihar Phase-3 Apartment Owners Association"
    society_addr = "Paruthippattu, Avadi, Chennai - 600071"

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <title>Flat Details - {flat}</title>
        <style>
            body {{
                font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
                color: #1e293b;
                margin: 0;
                padding: 24px;
                font-size: 13px;
                line-height: 1.5;
            }}
            .header-table {{
                width: 100%;
                border-bottom: 2px solid #0f172a;
                padding-bottom: 12px;
                margin-bottom: 20px;
            }}
            .society-title {{
                font-size: 18px;
                font-weight: bold;
                color: #0f172a;
                margin: 0 0 4px 0;
            }}
            .society-sub {{
                font-size: 12px;
                color: #64748b;
                margin: 0;
            }}
            .doc-title-badge {{
                display: inline-block;
                background: #e2e8f0;
                color: #0f172a;
                font-weight: bold;
                padding: 4px 10px;
                border-radius: 4px;
                font-size: 13px;
                margin-bottom: 16px;
            }}
            .section-heading {{
                font-size: 13px;
                font-weight: bold;
                color: #1e293b;
                border-bottom: 1px solid #cbd5e1;
                padding-bottom: 4px;
                margin-top: 18px;
                margin-bottom: 10px;
                text-transform: uppercase;
                letter-spacing: 0.5px;
            }}
            .info-table {{
                width: 100%;
                border-collapse: collapse;
                margin-bottom: 12px;
            }}
            .info-table th {{
                width: 32%;
                text-align: left;
                padding: 6px 8px;
                background-color: #f8fafc;
                color: #475569;
                font-weight: 600;
                border: 1px solid #e2e8f0;
                font-size: 12px;
            }}
            .info-table td {{
                padding: 6px 8px;
                border: 1px solid #e2e8f0;
                font-size: 12px;
            }}
            .footer {{
                margin-top: 30px;
                border-top: 1px dashed #cbd5e1;
                padding-top: 10px;
                font-size: 10px;
                color: #94a3b8;
                text-align: center;
            }}
        </style>
    </head>
    <body>
        <table class="header-table">
            <tr>
                <td>
                    <div class="society-title">{society_name}</div>
                    <div class="society-sub">{society_addr} | Registration No: 123/2022</div>
                </td>
                <td style="text-align: right; vertical-align: bottom;">
                    <div style="font-size: 11px; color: #64748b;">Generated: {today()}</div>
                </td>
            </tr>
        </table>

        <div style="text-align: center;">
            <span class="doc-title-badge">FLAT & OWNERSHIP SUMMARY DOSSIER</span>
        </div>

        <div class="section-heading">🏢 Property & Flat Specifications</div>
        <table class="info-table">
            <tr>
                <th>Flat Number</th>
                <td><strong style="font-size: 14px; color: #0f172a;">{flat}</strong></td>
            </tr>
            <tr>
                <th>Residential Block</th>
                <td>{block} (Floor: {floor})</td>
            </tr>
            <tr>
                <th>CGEWHO Reg. Number</th>
                <td><code>{cgewho_reg}</code></td>
            </tr>
            <tr>
                <th>Undivided Share of Land (UDS)</th>
                <td><strong>{uds} sq.ft</strong></td>
            </tr>
            <tr>
                <th>Dedicated Parking Slot(s)</th>
                <td>{slots_str}</td>
            </tr>
        </table>

        <div class="section-heading">⚡ Civic Utility & Tax Identifiers</div>
        <table class="info-table">
            <tr>
                <th>TANGEDCO EB Service No</th>
                <td><strong style="font-size: 13px; font-family: monospace;">{eb_no}</strong></td>
            </tr>
            <tr>
                <th>Greater Chennai Corporation Property Tax No</th>
                <td><strong style="font-size: 13px; font-family: monospace;">{tax_no}</strong></td>
            </tr>
        </table>

        <div class="section-heading">📜 Registered Ownership Details</div>
        <table class="info-table">
            <tr>
                <th>Registered Owner Name</th>
                <td><strong style="font-size: 13px;">{primary_owner.owner_name if primary_owner else 'Not Available'}</strong></td>
            </tr>
            <tr>
                <th>Contact Mobile</th>
                <td>{primary_owner.mobile_no or 'Not Available' if primary_owner else 'Not Available'}</td>
            </tr>
            <tr>
                <th>Registered Email</th>
                <td>{primary_owner.email or 'Not Available' if primary_owner else 'Not Available'}</td>
            </tr>
            <tr>
                <th>AoA Verification Status</th>
                <td>{primary_owner.registration_status if primary_owner else 'Active Record'}</td>
            </tr>
        </table>

        <div class="section-heading">💰 Association Standing & Contributions</div>
        <table class="info-table">
            <tr>
                <th>Corpus Fund Contribution</th>
                <td><strong>₹ {corpus_total:,.2f}</strong></td>
            </tr>
            <tr>
                <th>Current Maintenance Outstanding</th>
                <td><span style="color: {'#dc2626' if outstanding_total > 0 else '#16a34a'}; font-weight: bold;">₹ {outstanding_total:,.2f}</span> ({'Dues Outstanding' if outstanding_total > 0 else 'All Dues Cleared'})</td>
            </tr>
        </table>

        <div class="footer">
            This document is generated digitally from Kendriya Vihar Phase-3 Society ERP for resident records and administrative reference.<br>
            <a href="{profile_url}" style="display:inline-block; margin-top:8px; padding:5px 12px; background-color:#2563eb; color:#ffffff; text-decoration:none; border-radius:4px; font-weight:bold; font-size:10px;">&#8592; Back to Flat &amp; Ownership Profile</a>
        </div>
    </body>
    </html>
    """

    pdf_content = get_pdf(html)
    filename = f"Flat_Details_{flat}.pdf"

    frappe.response["filename"] = filename
    frappe.response["filecontent"] = pdf_content
    frappe.response["type"] = "download"
    frappe.response["content_type"] = "application/pdf"
    frappe.response["display_content_as"] = "attachment"

