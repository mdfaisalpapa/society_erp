frappe.ready(function () {
    if (!$("#guardTabs").length) return;

    let guardData = { visitors: [], permits: [], vehicles: [], counts: {} };

    function escapeHtml(str) {
        if (!str) return "";
        return $("<div>").text(str).html();
    }

    function showAlert(msg, type) {
        $("#guard-alert")
            .removeClass("d-none alert-success alert-danger alert-info alert-warning")
            .addClass("alert-" + (type || "info"))
            .html(msg);
    }

    function getVisitorBadge(status) {
        if (status === "Pending") return `<span class="badge badge-warning text-dark">⏳ Pending Resident</span>`;
        if (status === "Approved") return `<span class="badge badge-primary">✅ Approved (Check-In)</span>`;
        if (status === "Entered") return `<span class="badge badge-success">🟢 Inside</span>`;
        if (status === "Exited") return `<span class="badge badge-secondary">🚪 Exited</span>`;
        if (status === "Denied") return `<span class="badge badge-danger">❌ Denied</span>`;
        return `<span class="badge badge-light border">${escapeHtml(status)}</span>`;
    }

    function loadGuardData() {
        frappe.call({
            method: "society_erp.www.guard.index.get_guard_dashboard_data",
            callback: function (r) {
                if (r && r.message) {
                    guardData = r.message;
                    const c = guardData.counts || {};
                    $("#gbadge-visitors").text((c.pending || 0) + (c.approved || 0));
                    $("#gbadge-permits").text(c.permits || 0);
                    $("#gbadge-vehicles").text(c.vehicles || 0);
                    renderAll();
                }
            }
        });
    }

    function renderVisitors() {
        const $cont = $("#guard-visitors-container").empty();
        const q = ($("#guard-search-input").val() || "").trim().toLowerCase();
        const stFilter = $("#guard-visitor-status-filter").val() || "active";

        const list = (guardData.visitors || []).filter(v => {
            if (stFilter === "active" && !["Pending", "Approved", "Entered"].includes(v.status)) return false;
            if (!["active", "all"].includes(stFilter) && v.status !== stFilter) return false;
            if (!q) return true;
            return ["resident", "visitor_name", "purpose", "passcode", "vehicle_number"].some(
                f => (v[f] || "").toString().toLowerCase().includes(q)
            );
        });

        if (!list.length) {
            $cont.html(`<div class="text-center py-4 text-muted small">No matching visitor entries.</div>`);
            return;
        }

        let tableHtml = `
            <div class="d-none d-md-block table-responsive">
                <table class="table table-hover bg-white border rounded mb-0">
                    <thead class="thead-light">
                        <tr>
                            <th>Flat</th>
                            <th>Visitor</th>
                            <th>Type / Purpose</th>
                            <th>Passcode / Vehicle</th>
                            <th>Time</th>
                            <th>Status</th>
                            <th class="text-right">Gate Action</th>
                        </tr>
                    </thead>
                    <tbody>
        `;
        let cardsHtml = `<div class="d-md-none">`;

        list.forEach(v => {
            const actionBtn = v.status === "Approved"
                ? `<button type="button" class="btn btn-sm btn-success font-weight-bold btn-gate-status" data-id="${v.name}" data-action="Entered">✅ Check-In</button>`
                : (v.status === "Entered"
                    ? `<button type="button" class="btn btn-sm btn-outline-secondary font-weight-bold btn-gate-status" data-id="${v.name}" data-action="Exited">🚪 Check-Out</button>`
                    : `<span class="text-muted small">${v.status === "Pending" ? "Awaiting Resident" : "-"}</span>`);

            const timeInfo = [
                v.in_time_str ? `In: ${escapeHtml(v.in_time_str)}` : "",
                v.out_time_str ? `Out: ${escapeHtml(v.out_time_str)}` : ""
            ].filter(Boolean).join(" | ") || v.formatted_date;

            tableHtml += `
                <tr>
                    <td><span class="badge badge-dark">${escapeHtml(v.resident)}</span></td>
                    <td class="font-weight-bold text-dark">${escapeHtml(v.visitor_name)}</td>
                    <td class="small">${escapeHtml(v.entry_type || "Walk-in")} &bull; ${escapeHtml(v.purpose || "-")}</td>
                    <td class="small font-monospace">
                        ${v.passcode ? `<span class="badge badge-light border">🔑 ${escapeHtml(v.passcode)}</span>` : ""}
                        ${v.vehicle_number ? `<span class="badge badge-light border">🚗 ${escapeHtml(v.vehicle_number)}</span>` : ""}
                    </td>
                    <td class="small text-muted">${timeInfo}</td>
                    <td>${getVisitorBadge(v.status)}</td>
                    <td class="text-right">${actionBtn}</td>
                </tr>
            `;

            cardsHtml += `
                <div class="card p-3 mb-2 shadow-sm border">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="badge badge-dark">${escapeHtml(v.resident)}</span>
                        ${getVisitorBadge(v.status)}
                    </div>
                    <div class="font-weight-bold text-dark">${escapeHtml(v.visitor_name)}</div>
                    <div class="small text-muted mb-2">
                        ${escapeHtml(v.entry_type || "Walk-in")} &bull; ${escapeHtml(v.purpose || "-")} &bull; ${timeInfo}
                        ${v.passcode ? `<div>🔑 Passcode: <code>${escapeHtml(v.passcode)}</code></div>` : ""}
                        ${v.vehicle_number ? `<div>🚗 Vehicle: <code>${escapeHtml(v.vehicle_number)}</code></div>` : ""}
                    </div>
                    ${v.status === "Approved" || v.status === "Entered" ? `<div class="pt-2 border-top">${actionBtn}</div>` : ""}
                </div>
            `;
        });

        tableHtml += `</tbody></table></div>`;
        cardsHtml += `</div>`;
        $cont.html(tableHtml + cardsHtml);
    }

    function renderPermits() {
        const $cont = $("#guard-permits-container").empty();
        const q = ($("#guard-search-input").val() || "").trim().toLowerCase();

        const list = (guardData.permits || []).filter(p => {
            if (!q) return true;
            const passHit = (p.passes || []).some(wp =>
                (wp.worker_name || "").toLowerCase().includes(q) || (wp.passcode || "").toLowerCase().includes(q)
            );
            return passHit || ["flat_number", "contractor_name", "work_type", "name"].some(
                f => (p[f] || "").toString().toLowerCase().includes(q)
            );
        });

        if (!list.length) {
            $cont.html(`<div class="text-center py-4 text-muted small">No active approved work permits today.</div>`);
            return;
        }

        let tableHtml = `
            <div class="d-none d-md-block table-responsive">
                <table class="table table-hover bg-white border rounded mb-0">
                    <thead class="thead-light">
                        <tr>
                            <th>Flat</th>
                            <th>Permit / Work</th>
                            <th>Contractor</th>
                            <th>Valid Until</th>
                            <th>Active Worker Passes</th>
                        </tr>
                    </thead>
                    <tbody>
        `;
        let cardsHtml = `<div class="d-md-none">`;

        list.forEach(p => {
            const passesHtml = (p.passes || []).length
                ? p.passes.map(wp => `<span class="badge badge-light border mr-1 mb-1">👷 ${escapeHtml(wp.worker_name)} (<code>${escapeHtml(wp.passcode)}</code>)</span>`).join("")
                : `<span class="text-muted small">No worker passes issued</span>`;

            tableHtml += `
                <tr>
                    <td><span class="badge badge-dark">${escapeHtml(p.flat_number)}</span></td>
                    <td class="small"><strong>${escapeHtml(p.name)}</strong><div>${escapeHtml(p.work_type || "-")}</div></td>
                    <td class="small">${escapeHtml(p.contractor_name || "-")}${p.contractor_phone ? `<div class="text-muted">📞 ${escapeHtml(p.contractor_phone)}</div>` : ""}</td>
                    <td class="small">${escapeHtml(p.formatted_end)}</td>
                    <td>${passesHtml}</td>
                </tr>
            `;

            cardsHtml += `
                <div class="card p-3 mb-2 shadow-sm border">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="badge badge-dark">${escapeHtml(p.flat_number)}</span>
                        <span class="badge badge-success">Valid until ${escapeHtml(p.formatted_end)}</span>
                    </div>
                    <div class="font-weight-bold text-dark">${escapeHtml(p.contractor_name || "-")} (${escapeHtml(p.work_type || "-")})</div>
                    <div class="small text-muted mb-2">${escapeHtml(p.name)}${p.contractor_phone ? ` &bull; 📞 ${escapeHtml(p.contractor_phone)}` : ""}</div>
                    <div>${passesHtml}</div>
                </div>
            `;
        });

        tableHtml += `</tbody></table></div>`;
        cardsHtml += `</div>`;
        $cont.html(tableHtml + cardsHtml);
    }

    function renderVehicles() {
        const $cont = $("#guard-vehicles-container").empty();
        const q = ($("#guard-search-input").val() || "").trim().toLowerCase();

        const list = (guardData.vehicles || []).filter(v => {
            if (!q) return true;
            return ["flat", "registration_number", "make", "model", "parking_slot"].some(
                f => (v[f] || "").toString().toLowerCase().includes(q)
            );
        });

        if (!list.length) {
            $cont.html(`<div class="text-center py-4 text-muted small">No matching approved vehicles.</div>`);
            return;
        }

        let tableHtml = `
            <div class="d-none d-md-block table-responsive">
                <table class="table table-hover bg-white border rounded mb-0">
                    <thead class="thead-light">
                        <tr>
                            <th>Flat</th>
                            <th>Vehicle No</th>
                            <th>Type &amp; Model</th>
                            <th>Parking Slot</th>
                            <th>Sticker</th>
                        </tr>
                    </thead>
                    <tbody>
        `;
        let cardsHtml = `<div class="d-md-none">`;

        list.forEach(v => {
            const stickerBadge = v.sticker_handed_over
                ? `<span class="badge badge-success">🏷️ Issued</span>`
                : `<span class="badge badge-warning text-dark">⏳ Awaiting Pickup</span>`;

            tableHtml += `
                <tr>
                    <td><span class="badge badge-dark">${escapeHtml(v.flat)}</span></td>
                    <td class="font-weight-bold font-monospace">${escapeHtml(v.registration_number)}</td>
                    <td class="small">${escapeHtml(v.vehicle_type)} &bull; ${escapeHtml(v.make || "")} ${escapeHtml(v.model || "")} (${escapeHtml(v.color || "-")})</td>
                    <td class="small font-monospace">${escapeHtml(v.parking_slot || "-")}</td>
                    <td>${stickerBadge}</td>
                </tr>
            `;

            cardsHtml += `
                <div class="card p-3 mb-2 shadow-sm border">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="badge badge-dark">${escapeHtml(v.flat)}</span>
                        ${stickerBadge}
                    </div>
                    <div class="font-weight-bold font-monospace text-dark">${escapeHtml(v.registration_number)}</div>
                    <div class="small text-muted">${escapeHtml(v.vehicle_type)} &bull; ${escapeHtml(v.make || "")} ${escapeHtml(v.model || "")} (${escapeHtml(v.color || "-")})</div>
                    ${v.parking_slot ? `<div class="small mt-1">🅿️ ${escapeHtml(v.parking_slot)}</div>` : ""}
                </div>
            `;
        });

        tableHtml += `</tbody></table></div>`;
        cardsHtml += `</div>`;
        $cont.html(tableHtml + cardsHtml);
    }

    function renderAll() {
        renderVisitors();
        renderPermits();
        renderVehicles();
    }

    $("#guard-search-input").on("input", renderAll);
    $("#guard-visitor-status-filter").on("change", renderVisitors);
    $("#btn-guard-refresh").on("click", loadGuardData);

    $('a[data-toggle="pill"]').on("shown.bs.tab", function (e) {
        const isVisitors = $(e.target).attr("id") === "gtab-visitors";
        $("#guard-visitor-status-filter").toggleClass("d-none", !isVisitors);
    });

    $("#form-verify-passcode").on("submit", function (e) {
        e.preventDefault();
        const code = $("#guard-passcode-input").val().trim();
        if (!code) return;
        frappe.call({
            method: "society_erp.www.guard.index.verify_gate_passcode",
            args: { passcode: code },
            callback: function (r) {
                const res = r && r.message;
                const $out = $("#passcode-result").removeClass("d-none");
                if (!res || !res.valid) {
                    $out.html(`<div class="alert alert-danger py-2 px-3 small mb-0">❌ ${escapeHtml((res && res.message) || ("Invalid/Inactive Pass: " + ((res && res.status) || "")))}</div>`);
                    return;
                }
                const checkInBtn = res.type === "Visitor" && res.status === "Approved"
                    ? `<button type="button" class="btn btn-sm btn-success ml-2 font-weight-bold btn-gate-status" data-id="${res.docname}" data-action="Entered">✅ Check-In Now</button>`
                    : "";
                $out.html(`
                    <div class="alert alert-success py-2 px-3 small mb-0 d-flex justify-content-between align-items-center flex-wrap">
                        <div>
                            ✅ <strong>${escapeHtml(res.type)}: ${escapeHtml(res.name)}</strong> &bull; Flat: <strong>${escapeHtml(res.flat)}</strong> &bull; ${escapeHtml(res.status)}
                        </div>
                        ${checkInBtn}
                    </div>
                `);
            }
        });
    });

    $("#walkin-entry-type").on("change", function () {
        const purposeMap = {
            "Walk-in": "Guest",
            "Delivery": "Delivery",
            "Service Staff": "Service"
        };
        if (purposeMap[$(this).val()]) {
            $("#walkin-purpose").val(purposeMap[$(this).val()]);
        }
    });

    $("#form-walkin-visitor").on("submit", function (e) {
        e.preventDefault();
        const $btn = $("#btn-submit-walkin").prop("disabled", true).text("Logging…");
        frappe.call({
            method: "society_erp.www.guard.index.log_walkin_visitor",
            args: {
                flat: $("#walkin-flat").val(),
                visitor_name: $("#walkin-name").val().trim(),
                entry_type: $("#walkin-entry-type").val(),
                purpose: $("#walkin-purpose").val(),
                vehicle_number: $("#walkin-vehicle").val().trim()
            },
            callback: function (r) {
                $btn.prop("disabled", false).text("Notify Resident & Log");
                $("#modal-walkin").modal("hide");
                $("#form-walkin-visitor")[0].reset();
                if (r && r.message && r.message.status === "success") {
                    showAlert(r.message.message, "success");
                    loadGuardData();
                }
            },
            error: function () {
                $btn.prop("disabled", false).text("Notify Resident & Log");
            }
        });
    });

    $(document).on("click", ".btn-gate-status", function () {
        const $b = $(this);
        frappe.call({
            method: "society_erp.www.guard.index.update_visitor_gate_status",
            args: { visitor_log_id: $b.data("id"), action: $b.data("action") },
            callback: function (r) {
                if (r && r.message && r.message.status === "success") {
                    showAlert(r.message.message, "success");
                    $("#passcode-result").addClass("d-none").empty();
                    loadGuardData();
                }
            }
        });
    });

    loadGuardData();
});
