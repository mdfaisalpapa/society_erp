import frappe
from frappe.utils import format_date
from society_erp.resident_portal import get_verified_owner_records
from society_erp.api.utils import portal_api

@frappe.whitelist()
@portal_api
def get_work_permits(for_user: str = None) -> dict:
    """Fetch active work permits and contractor passes with full schedule details."""
    owners = get_verified_owner_records(user_override=for_user)
    flats = sorted({o.flat for o in owners if o.flat})

    if not flats:
        return {"permits": [], "count": 0, "summary_text": "No active flats found."}

    permits = frappe.get_all(
        "Work Permit",
        filters={"flat_number": ["in", flats]},
        fields=["name", "contractor_name", "work_type", "start_date", "end_date", "status"],
        order_by="creation desc",
        limit_page_length=20
    )

    lines = []
    for p in permits:
        s_date = format_date(p.start_date, "dd-MM-yyyy") if p.start_date else "-"
        e_date = format_date(p.end_date, "dd-MM-yyyy") if p.end_date else "-"
        lines.append(f"• *{p.work_type}* (Contractor: {p.contractor_name})\n  Dates: {s_date} to {e_date} | Status: `{p.status}`\n  Permit No: #{p.name}")

    summary_text = "\n\n".join(lines) if lines else "No renovation or work permits currently logged for your flat."

    return {
        "permits": permits,
        "count": len(permits),
        "summary_text": summary_text
    }


def send_work_permit_gate_pass_email(doc):
    """Send formatted Work Permit Gate Pass email to the Flat Owner upon approval."""
    from frappe.utils import escape_html, get_url, today

    owner_rec = frappe.db.get_value(
        "Owners",
        {"flat": doc.flat_number, "active": 1},
        ["owner_name", "mobile_no", "email", "linked_user"],
        as_dict=True,
    )

    recipient = ""
    if owner_rec:
        recipient = (owner_rec.get("email") or owner_rec.get("linked_user") or "").strip()
    if not recipient and doc.owner and "@" in doc.owner and not doc.owner.startswith("bot_user@") and doc.owner != "Administrator":
        recipient = doc.owner.strip()

    if not recipient:
        frappe.log_error(
            title="Work Permit Gate Pass Email Skipped",
            message=f"No active owner email found for Flat {doc.flat_number} (Permit {doc.name}).",
        )
        return False

    owner_name = escape_html((owner_rec.get("owner_name") if owner_rec else None) or doc.flat_number or "-")
    owner_mobile = escape_html((owner_rec.get("mobile_no") if owner_rec else None) or "N/A")
    flat_no = escape_html(doc.flat_number or "-")
    work_type = escape_html(doc.work_type or "-")
    remarks_html = (
        f"<div style='color:#555;font-size:12px;margin-top:4px;'>Remarks: {escape_html(doc.remarks)}</div>"
        if doc.remarks
        else ""
    )
    contractor_name = escape_html(doc.contractor_name or "-")
    contractor_phone = escape_html(doc.get("contractor_phone") or "")
    agency_display = f"{contractor_name} ({contractor_phone})" if contractor_phone else contractor_name

    start_str = format_date(doc.start_date, "dd-MM-yyyy") if doc.start_date else "-"
    end_str = format_date(doc.end_date, "dd-MM-yyyy") if doc.end_date else "-"
    utr_str = escape_html(doc.get("payment_reference_no") or "-")
    approved_by = escape_html(doc.get("approved_by") or "AoA Committee Member")
    approval_date_str = (
        format_date(doc.get("approval_date"), "dd-MM-yyyy")
        if doc.get("approval_date")
        else format_date(today(), "dd-MM-yyyy")
    )
    portal_url = get_url("/resident/work_permits")

    subject = f"Work Permit Gate Pass Approved — {doc.name} (Flat {doc.flat_number})"
    message = f"""
    <div style="font-family: Arial, Helvetica, sans-serif; max-width: 720px; margin: 0 auto; color: #222;">
        <table style="width: 100%; border-collapse: collapse; border: 1.5px solid #333; font-size: 13px;">
            <thead>
                <tr>
                    <th colspan="3" style="background: #f4f6f9; padding: 12px; text-align: center; border-bottom: 1.5px solid #333;">
                        <div style="font-size: 15px; font-weight: bold; color: #1a237e;">
                            AOA, Kendriya Vihar Phase &ndash; III, Paruthipattu, Avadi, Chennai &ndash; 600071
                        </div>
                        <div style="font-size: 14px; font-weight: bold; margin-top: 6px; letter-spacing: 0.5px;">
                            GATE PASS FOR INTERIOR &amp; CIVIL WORKS
                        </div>
                        <div style="margin-top: 6px; font-size: 12px; font-weight: normal;">
                            Permit ID: <strong>{escape_html(doc.name)}</strong> &nbsp;|&nbsp;
                            Status: <span style="background:#2e7d32;color:#fff;padding:2px 8px;border-radius:3px;font-weight:bold;">APPROVED</span>
                        </div>
                    </th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td style="width: 38%; padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Name of Beneficiary &amp; Contact No.</td>
                    <td colspan="2" style="padding: 8px 10px; border: 1px solid #999;">{owner_name} ({owner_mobile})</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Block &amp; Flat No.</td>
                    <td colspan="2" style="padding: 8px 10px; border: 1px solid #999;"><strong>{flat_no}</strong></td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Type of work engaged</td>
                    <td colspan="2" style="padding: 8px 10px; border: 1px solid #999;">{work_type}{remarks_html}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Name of the Agency &amp; Contact Number</td>
                    <td colspan="2" style="padding: 8px 10px; border: 1px solid #999;">{agency_display}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Duration of work (Date)</td>
                    <td style="width: 31%; padding: 8px 10px; border: 1px solid #999;"><strong>From:</strong> {start_str}</td>
                    <td style="width: 31%; padding: 8px 10px; border: 1px solid #999;"><strong>To:</strong> {end_str}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Working Hours</td>
                    <td style="padding: 8px 10px; border: 1px solid #999;">09:30 AM to 06:00 PM</td>
                    <td style="padding: 8px 10px; border: 1px solid #999;">No work on Sundays &amp; Holidays</td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">
                        Deposit Amount Rs. 5,000/-
                        <div style="font-weight:normal;font-size:11px;color:#555;">UPI Ref: {utr_str}</div>
                    </td>
                    <td style="padding: 8px 10px; border: 1px solid #999;">Refundable amount: <strong>Rs. 4,000/-</strong></td>
                    <td style="padding: 8px 10px; border: 1px solid #999;">Non-refundable amount: <strong>Rs. 1,000/-</strong></td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Pass requested by</td>
                    <td colspan="2" style="padding: 8px 10px; border: 1px solid #999;">{owner_name} ({flat_no})</td>
                </tr>
                <tr>
                    <td colspan="3" style="padding: 8px 10px; border: 1px solid #999; background: #fff8e1; font-size: 12px;">
                        <strong>Note:</strong> It is the responsibility of beneficiary to clear the debris, Plywoods, Carton boxes &amp; thermocol etc.
                    </td>
                </tr>
                <tr>
                    <td style="padding: 8px 10px; border: 1px solid #999; font-weight: bold; background: #fafafa;">Pass issued by<br><span style="font-weight:normal;font-size:11px;color:#555;">(AOA Office Bearer)</span></td>
                    <td colspan="2" style="padding: 8px 10px; border: 1px solid #999;">
                        <strong>{approved_by}</strong> (AoA Committee Member)<br>
                        <span style="font-size:11px;color:#555;">Digitally Approved on {approval_date_str}</span>
                    </td>
                </tr>
            </tbody>
        </table>
        <p style="margin-top: 14px; font-size: 12px; color: #444;">
            You can now generate individual worker gate passcodes for security verification from the Resident Portal:
            <a href="{portal_url}" style="color: #1565c0; font-weight: bold;">Manage Work Permits &amp; Worker Passes</a>
        </p>
    </div>
    """

    try:
        frappe.sendmail(
            recipients=[recipient],
            subject=subject,
            message=message,
            reference_doctype="Work Permit",
            reference_name=doc.name,
            now=True,
        )
        return True
    except Exception as e:
        frappe.log_error(
            title="Work Permit Gate Pass Email Error",
            message=f"Failed to send gate pass email for {doc.name} to {recipient}: {str(e)}",
        )
        return False
