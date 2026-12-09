import os
import frappe
from frappe import _
from frappe.utils import get_url, now_datetime


def _get_firebase_app():
    """Initialize Firebase Admin SDK once using site_config.json 'firebase_service_account_path'."""
    try:
        import firebase_admin
        from firebase_admin import credentials
    except ImportError:
        return None

    if firebase_admin._apps:
        return firebase_admin.get_app()

    sa_path = frappe.conf.get("firebase_service_account_path") or frappe.get_site_path("firebase-service-account.json")
    if not sa_path or not os.path.exists(sa_path):
        return None

    cred = credentials.Certificate(sa_path)
    return firebase_admin.initialize_app(cred)


@frappe.whitelist(methods=["POST"])
def register_fcm_token(fcm_token, platform="Android"):
    """Register or refresh an FCM device token for the currently logged-in resident."""
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw(_("Please login to register device notifications."), frappe.PermissionError)

    token = (fcm_token or "").strip()
    if not token:
        frappe.throw(_("FCM token is required."))

    from society_erp.resident_portal import get_verified_owner_records
    flat = None
    try:
        records = get_verified_owner_records()
        if records:
            flat = records[0].flat
    except Exception:
        pass

    existing = frappe.db.get_value("Resident Device Token", {"fcm_token": token}, "name")
    if existing:
        frappe.db.set_value(
            "Resident Device Token",
            existing,
            {"user": user, "flat": flat, "platform": platform or "Android", "is_active": 1, "last_seen": now_datetime()},
        )
    else:
        doc = frappe.get_doc({
            "doctype": "Resident Device Token",
            "user": user,
            "flat": flat,
            "platform": platform or "Android",
            "fcm_token": token,
            "is_active": 1,
            "last_seen": now_datetime(),
        })
        doc.insert(ignore_permissions=True)

    frappe.db.commit()
    return {"status": "success", "flat": flat}


def send_gate_call_fcm(doc):
    """Send high-priority FCM data push to trigger incoming-call-style ring on resident Android devices."""
    if not doc.resident:
        return 0

    from society_erp.api.visitor import find_flat_resident_users
    users = find_flat_resident_users(doc.resident)
    if not users:
        return 0

    tokens = frappe.get_all(
        "Resident Device Token",
        filters={"user": ["in", users], "is_active": 1},
        pluck="fcm_token",
    )
    if not tokens:
        return 0

    app = _get_firebase_app()
    if not app:
        return 0

    from firebase_admin import messaging

    photo_url = ""
    if getattr(doc, "visitor_photo", None):
        photo_url = get_url(doc.visitor_photo)

    data_payload = {
        "type": "gate_call",
        "visitor_log_id": str(doc.name),
        "flat": str(doc.resident),
        "visitor_name": str(doc.visitor_name or "Visitor"),
        "purpose": str(getattr(doc, "purpose", None) or "Guest"),
        "vehicle_number": str(getattr(doc, "vehicle_number", None) or ""),
        "visitor_photo": photo_url,
    }

    sent = 0
    for tok in set(tokens):
        try:
            msg = messaging.Message(
                data=data_payload,
                token=tok,
                android=messaging.AndroidConfig(priority="high", ttl=30),
            )
            messaging.send(msg, app=app)
            sent += 1
        except Exception as e:
            err_str = str(e)
            if "Unregistered" in err_str or "Requested entity was not found" in err_str:
                frappe.db.set_value("Resident Device Token", {"fcm_token": tok}, "is_active", 0)
            else:
                frappe.log_error(title="FCM Gate Call Error", message=f"Token {tok[:12]}...: {err_str}")

    return sent


@frappe.whitelist(methods=["POST"])
def ring_resident_gate_call(visitor_log_id):
    """Called by Security Guard from /guard to ring the resident's Android app for a pending visitor."""
    from society_erp.www.guard.index import check_guard_access
    if not check_guard_access():
        frappe.throw(_("Access Denied: Security Guard authorization required."), frappe.PermissionError)

    doc = frappe.get_doc("Visitor Log", visitor_log_id)
    sent = send_gate_call_fcm(doc)
    if sent:
        return {"status": "success", "sent": sent, "message": _("Ringing {0} resident device(s) for Flat {1}.").format(sent, doc.resident)}
    return {"status": "no_devices", "sent": 0, "message": _("No active Android app devices registered for Flat {0}. Use Intercom instead.").format(doc.resident)}


@frappe.whitelist(methods=["POST"])
def respond_gate_call_from_app(visitor_log_id, action):
    """Called by native Android GateCallActionReceiver / GateCallActivity to allow or deny entry."""
    from society_erp.api.visitor import respond_visitor_entry
    return respond_visitor_entry(visitor_log_id=visitor_log_id, action=action)


@frappe.whitelist(allow_guest=True)
def get_app_version():
    """Return latest Android APK version metadata for in-app self-update checks."""
    return {
        "version_code": int(frappe.conf.get("android_app_version_code") or 1),
        "version_name": str(frappe.conf.get("android_app_version_name") or "1.0.0"),
        "apk_url": str(frappe.conf.get("android_app_apk_url") or ""),
        "force_update": bool(frappe.conf.get("android_app_force_update") or False),
        "release_notes": str(frappe.conf.get("android_app_release_notes") or ""),
    }


def deactivate_user_fcm_tokens(login_manager=None):
    """Deactivate FCM device tokens for the logging-out user so they stop receiving gate rings."""
    user = getattr(login_manager, "user", None) or getattr(frappe.session, "user", None)
    if user and user not in ("Guest", "Administrator"):
        frappe.db.set_value("Resident Device Token", {"user": user, "is_active": 1}, "is_active", 0)
        frappe.db.commit()
