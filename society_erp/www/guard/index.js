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

    const CACHE_KEY = "kvc3_guard_cache_v1";
    const QUEUE_KEY = "kvc3_guard_pending_actions_v1";

    function updateSyncStatus(isOnline, timestampStr) {
        const $el = $("#guard-sync-status");
        const ts = timestampStr || new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
        if (isOnline) {
            $el.removeClass("badge-warning text-dark badge-light").addClass("badge-success").text(`🟢 Online • Synced ${ts}`);
        } else {
            $el.removeClass("badge-success badge-light").addClass("badge-warning text-dark").text(`🟠 Offline Cache (${ts})`);
        }
    }

    function saveGuardCache(data) {
        try {
            const payload = { data, cachedAt: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) };
            localStorage.setItem(CACHE_KEY, JSON.stringify(payload));
            updateSyncStatus(true, payload.cachedAt);
        } catch (e) {}
    }

    function loadGuardCache() {
        try {
            const raw = localStorage.getItem(CACHE_KEY);
            if (!raw) return false;
            const parsed = JSON.parse(raw);
            if (parsed && parsed.data) {
                guardData = parsed.data;
                applyGuardCountsAndRender();
                updateSyncStatus(false, parsed.cachedAt || "Cached");
                return true;
            }
        } catch (e) {}
        return false;
    }

    function getPendingQueue() {
        try {
            return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
        } catch (e) {
            return [];
        }
    }

    function savePendingQueue(queue) {
        try {
            localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
        } catch (e) {}
        const $qb = $("#guard-queue-badge");
        if (queue.length) {
            $qb.removeClass("d-none").text(`⏳ ${queue.length} pending sync`);
        } else {
            $qb.addClass("d-none").text("");
        }
    }

    function enqueueAction(method, args) {
        const q = getPendingQueue();
        q.push({ method, args, queuedAt: Date.now() });
        savePendingQueue(q);
    }

    async function flushPendingQueue() {
        const q = getPendingQueue();
        if (!q.length) return;
        const remaining = [];
        for (const item of q) {
            try {
                await new Promise((resolve, reject) => {
                    frappe.call({
                        method: item.method,
                        args: item.args,
                        callback: r => (r && !r.exc ? resolve(r) : reject(r)),
                        error: err => reject(err)
                    });
                });
            } catch (e) {
                remaining.push(item);
            }
        }
        savePendingQueue(remaining);
    }

    function applyGuardCountsAndRender() {
        const c = guardData.counts || {};
        $("#gbadge-visitors").text((c.pending || 0) + (c.approved || 0));
        $("#gbadge-permits").text(c.permits || 0);
        $("#gbadge-vehicles").text(c.vehicles || 0);
        renderAll();
    }

    async function loadGuardData() {
        await flushPendingQueue();
        frappe.call({
            method: "society_erp.www.guard.index.get_guard_dashboard_data",
            callback: function (r) {
                if (r && r.message) {
                    guardData = r.message;
                    applyGuardCountsAndRender();
                    saveGuardCache(guardData);
                }
            },
            error: function () {
                if (!loadGuardCache()) {
                    updateSyncStatus(false, "No Cache");
                    showAlert("⚠️ Network unreachable and no cached gate data available yet.", "warning");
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
            const callLabel = v.resident_contact_type === "Intercom"
                ? `📞 Intercom (${escapeHtml(v.resident_phone)})`
                : "📞 Call";
            const callBtn = v.resident_phone
                ? `<a href="tel:${escapeHtml(v.resident_phone)}" class="btn btn-sm btn-outline-primary font-weight-bold ml-1" title="Call ${escapeHtml(v.resident_contact_name || v.resident)}">${callLabel}</a>`
                : "";
            const ringBtn = `<button type="button" class="btn btn-sm btn-warning text-dark font-weight-bold ml-1 btn-ring-resident" data-id="${v.name}" title="Ring Resident App">🔔 Ring</button>`;
            const actionBtn = v.status === "Approved"
                ? `<button type="button" class="btn btn-sm btn-success font-weight-bold btn-gate-status" data-id="${v.name}" data-action="Entered">✅ Check-In</button>`
                : (v.status === "Entered"
                    ? `<button type="button" class="btn btn-sm btn-outline-secondary font-weight-bold btn-gate-status" data-id="${v.name}" data-action="Exited">🚪 Check-Out</button>`
                    : (v.status === "Pending"
                        ? `<span class="text-muted small mr-1">Awaiting Resident</span>${ringBtn}${callBtn}`
                        : `<span class="text-muted small">-</span>`));

            const timeInfo = [
                v.in_time_str ? `In: ${escapeHtml(v.in_time_str)}` : "",
                v.out_time_str ? `Out: ${escapeHtml(v.out_time_str)}` : ""
            ].filter(Boolean).join(" | ") || v.formatted_date;

            tableHtml += `
                <tr>
                    <td><span class="badge badge-dark">${escapeHtml(v.resident)}</span></td>
                    <td class="font-weight-bold text-dark">
                        ${escapeHtml(v.visitor_name)}
                        ${v.visitor_photo ? `<div><a href="${v.visitor_photo}" target="_blank" class="badge badge-light border text-primary" style="font-size:10px;">📷 Photo</a></div>` : ""}
                    </td>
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
                        ${v.visitor_photo ? `<div class="mt-1"><a href="${v.visitor_photo}" target="_blank" class="badge badge-light border text-primary">📷 View Visitor Photo</a></div>` : ""}
                    </div>
                    ${v.status === "Approved" || v.status === "Entered" || v.status === "Pending" ? `<div class="pt-2 border-top">${actionBtn}</div>` : ""}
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

    let qrStream = null;
    let qrRafId = null;
    let html5QrInstance = null;

    function stopQrScanner() {
        if (qrRafId) {
            cancelAnimationFrame(qrRafId);
            qrRafId = null;
        }
        if (qrStream) {
            qrStream.getTracks().forEach(t => t.stop());
            qrStream = null;
        }
        if (html5QrInstance) {
            html5QrInstance.stop().catch(() => {});
            html5QrInstance = null;
        }
        $("#qr-video-preview").addClass("d-none").attr("srcObject", null);
        $("#qr-reader-fallback").empty();
    }

    function handleScannedCode(rawCode) {
        const code = (rawCode || "").trim();
        if (!code) return;
        stopQrScanner();
        $("#modal-qr-scanner").modal("hide");
        $("#guard-passcode-input").val(code);
        $("#form-verify-passcode").trigger("submit");
    }

    $("#modal-qr-scanner").on("hidden.bs.modal", stopQrScanner);

    $("#btn-scan-qr").on("click", async function () {
        $("#modal-qr-scanner").modal("show");
        const $status = $("#qr-scanner-status").text("Starting camera…");

        if ("BarcodeDetector" in window && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
            try {
                const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
                qrStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
                const video = document.getElementById("qr-video-preview");
                video.srcObject = qrStream;
                await video.play();
                $("#qr-video-preview").removeClass("d-none");
                $status.text("Point camera at the QR code…");

                const scanFrame = async () => {
                    if (!qrStream) return;
                    try {
                        const codes = await detector.detect(video);
                        if (codes && codes.length && codes[0].rawValue) {
                            handleScannedCode(codes[0].rawValue);
                            return;
                        }
                    } catch (e) {}
                    qrRafId = requestAnimationFrame(scanFrame);
                };
                qrRafId = requestAnimationFrame(scanFrame);
                return;
            } catch (err) {
                stopQrScanner();
            }
        }

        // Fallback to html5-qrcode library if BarcodeDetector is unavailable
        const startFallback = () => {
            if (!window.Html5Qrcode) {
                $status.text("Camera QR scanner unavailable in this browser. Please enter the passcode manually.");
                return;
            }
            html5QrInstance = new window.Html5Qrcode("qr-reader-fallback");
            html5QrInstance.start(
                { facingMode: "environment" },
                { fps: 10, qrbox: { width: 220, height: 220 } },
                decodedText => handleScannedCode(decodedText),
                () => {}
            ).then(() => {
                $status.text("Point camera at the QR code…");
            }).catch(() => {
                $status.text("Unable to access camera. Check browser camera permissions.");
            });
        };

        if (window.Html5Qrcode) {
            startFallback();
        } else {
            $.getScript("https://unpkg.com/html5-qrcode@2.3.8/html5-qrcode.min.js")
                .done(startFallback)
                .fail(() => $status.text("Could not load QR scanner library. Enter passcode manually."));
        }
    });

    let walkinPhotoDataUrl = "";
    let checkinPhotoDataUrl = "";

    function resizeImageToDataUrl(file, maxDim = 800, quality = 0.75) {
        return new Promise((resolve, reject) => {
            if (!file) { resolve(""); return; }
            const reader = new FileReader();
            reader.onload = ev => {
                const img = new Image();
                img.onload = () => {
                    let w = img.width;
                    let h = img.height;
                    if (w > maxDim || h > maxDim) {
                        if (w >= h) { h = Math.round((h * maxDim) / w); w = maxDim; }
                        else { w = Math.round((w * maxDim) / h); h = maxDim; }
                    }
                    const canvas = document.createElement("canvas");
                    canvas.width = w;
                    canvas.height = h;
                    canvas.getContext("2d").drawImage(img, 0, 0, w, h);
                    resolve(canvas.toDataURL("image/jpeg", quality));
                };
                img.onerror = reject;
                img.src = ev.target.result;
            };
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
    }

    $("#walkin-photo-input").on("change", async function () {
        const f = this.files && this.files[0];
        if (!f) return;
        try {
            walkinPhotoDataUrl = await resizeImageToDataUrl(f);
            $("#walkin-photo-preview").attr("src", walkinPhotoDataUrl).removeClass("d-none");
            $("#walkin-photo-clear").removeClass("d-none");
        } catch (e) {
            walkinPhotoDataUrl = "";
        }
    });

    $("#walkin-photo-clear").on("click", function () {
        walkinPhotoDataUrl = "";
        $("#walkin-photo-input").val("");
        $("#walkin-photo-preview").addClass("d-none").attr("src", "");
        $(this).addClass("d-none");
    });

    $(document).on("change", "#checkin-photo-input", async function () {
        const f = this.files && this.files[0];
        if (!f) return;
        try {
            checkinPhotoDataUrl = await resizeImageToDataUrl(f);
            $("#checkin-photo-preview").attr("src", checkinPhotoDataUrl).removeClass("d-none");
        } catch (e) {
            checkinPhotoDataUrl = "";
        }
    });

    function renderVerifyResult(res, isOffline) {
        checkinPhotoDataUrl = "";
        const $out = $("#passcode-result").removeClass("d-none");
        if (!res || !res.valid) {
            $out.html(`<div class="alert alert-danger py-2 px-3 small mb-0">❌ ${escapeHtml((res && res.message) || ("Invalid/Inactive Pass: " + ((res && res.status) || "")))}</div>`);
            return;
        }
        const canCheckIn = (res.type === "Visitor" && res.status === "Approved") || res.type === "Contractor Worker";
        const photoPicker = canCheckIn ? `
            <label class="btn btn-sm btn-outline-secondary mb-0 ml-2" for="checkin-photo-input" title="Capture optional visitor photo">
                📷 Photo
            </label>
            <input type="file" id="checkin-photo-input" accept="image/*" capture="environment" class="d-none">
            <img id="checkin-photo-preview" src="" alt="Preview" class="rounded border d-none ml-1" style="height:30px;width:30px;object-fit:cover;">
        ` : "";
        const checkInBtn = res.type === "Visitor" && res.status === "Approved"
            ? `<button type="button" class="btn btn-sm btn-success ml-2 font-weight-bold btn-gate-status" data-id="${res.docname}" data-action="Entered" data-use-checkin-photo="1">✅ Check-In Now</button>`
            : (res.type === "Contractor Worker"
                ? `<button type="button" class="btn btn-sm btn-success ml-2 font-weight-bold btn-worker-checkin" data-id="${res.docname}" data-use-checkin-photo="1">✅ Allow Entry (Check-In)</button>`
                : "");
        $out.html(`
            <div class="alert alert-success py-2 px-3 small mb-0 d-flex justify-content-between align-items-center flex-wrap">
                <div>
                    ✅ <strong>${escapeHtml(res.type)}: ${escapeHtml(res.name)}</strong> &bull; Flat: <strong>${escapeHtml(res.flat)}</strong> &bull; ${escapeHtml(res.status)}
                    ${isOffline ? `<span class="badge badge-warning text-dark ml-1">Offline Cache</span>` : ""}
                </div>
                <div class="d-flex align-items-center mt-1 mt-md-0">
                    ${photoPicker}
                    ${checkInBtn}
                </div>
            </div>
        `);
    }

    function verifyPasscodeOffline(code) {
        const v = (guardData.visitors || []).find(x => (x.passcode || "").trim() === code);
        if (v) {
            return {
                valid: ["Approved", "Pre-Approved"].includes(v.status),
                type: "Visitor",
                docname: v.name,
                flat: v.resident,
                name: v.visitor_name,
                status: v.status
            };
        }
        for (const p of (guardData.permits || [])) {
            const wp = (p.passes || []).find(x => (x.passcode || "").trim() === code);
            if (wp) {
                return {
                    valid: true,
                    type: "Contractor Worker",
                    docname: wp.name,
                    flat: p.flat_number,
                    name: wp.worker_name,
                    status: `Worker: Active | Permit: Approved`
                };
            }
        }
        return { valid: false, message: `No cached Visitor or Worker Pass found for '${code}'.` };
    }

    $("#form-verify-passcode").on("submit", function (e) {
        e.preventDefault();
        const code = $("#guard-passcode-input").val().trim();
        if (!code) return;
        frappe.call({
            method: "society_erp.www.guard.index.verify_gate_passcode",
            args: { passcode: code },
            callback: function (r) {
                renderVerifyResult(r && r.message, false);
            },
            error: function () {
                updateSyncStatus(false);
                renderVerifyResult(verifyPasscodeOffline(code), true);
            }
        });
    });

    // --- Fast Block + Search Flat Picker for Walk-in Modal ---
    const allFlats = (() => {
        try {
            return JSON.parse(document.getElementById("guard-flats-json")?.textContent || "[]");
        } catch (e) {
            return [];
        }
    })();

    const blockSet = [];
    allFlats.forEach(fl => {
        const blk = fl.includes("-") ? fl.split("-")[0] : "Other";
        if (!blockSet.includes(blk)) blockSet.push(blk);
    });
    const $walkinBlock = $("#walkin-block-filter");
    blockSet.forEach(b => $walkinBlock.append(new Option(b, b)));

    function refreshWalkinFlatOptions() {
        const blk = ($walkinBlock.val() || "").trim();
        const q = ($("#walkin-flat-search").val() || "").trim().toUpperCase();
        const $flat = $("#walkin-flat").empty();

        if (!blk && !q) {
            $flat.append('<option value="">Select Block or type flat above…</option>');
            return;
        }

        const matches = allFlats.filter(fl => {
            const fBlk = fl.includes("-") ? fl.split("-")[0] : "Other";
            if (blk && fBlk !== blk) return false;
            if (q && !fl.toUpperCase().includes(q)) return false;
            return true;
        });

        if (!matches.length) {
            $flat.append('<option value="">No matching flats found</option>');
            return;
        }

        const capped = matches.slice(0, 120);
        if (matches.length > 1) {
            $flat.append(`<option value="">Select Flat (${matches.length} found)…</option>`);
        }
        capped.forEach(fl => $flat.append(new Option(fl, fl)));

        const exact = matches.find(fl => fl.toUpperCase() === q);
        if (exact) {
            $flat.val(exact);
        } else if (matches.length === 1) {
            $flat.val(matches[0]);
        }
    }

    $walkinBlock.on("change", refreshWalkinFlatOptions);
    $("#walkin-flat-search").on("input", refreshWalkinFlatOptions);
    $("#modal-walkin").on("shown.bs.modal", function () {
        refreshWalkinFlatOptions();
        $("#walkin-flat-search").trigger("focus");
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
                vehicle_number: $("#walkin-vehicle").val().trim(),
                visitor_photo_data: walkinPhotoDataUrl || null
            },
            callback: function (r) {
                $btn.prop("disabled", false).text("Notify Resident & Log");
                $("#modal-walkin").modal("hide");
                $("#form-walkin-visitor")[0].reset();
                $("#walkin-photo-clear").trigger("click");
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

    $(document).on("click", ".btn-ring-resident", function () {
        const $b = $(this).prop("disabled", true);
        frappe.call({
            method: "society_erp.api.fcm_gate_call.ring_resident_gate_call",
            args: { visitor_log_id: $b.data("id") },
            callback: function (r) {
                $b.prop("disabled", false);
                const res = r && r.message;
                if (res) {
                    showAlert(res.message, res.status === "success" ? "success" : "warning");
                }
            },
            error: function () {
                $b.prop("disabled", false);
            }
        });
    });

    $(document).on("click", ".btn-worker-checkin", function () {
        const $b = $(this).prop("disabled", true);
        const photoData = $b.data("use-checkin-photo") ? (checkinPhotoDataUrl || null) : null;
        frappe.call({
            method: "society_erp.www.guard.index.log_worker_gate_entry",
            args: { worker_pass_id: $b.data("id"), visitor_photo_data: photoData },
            callback: function (r) {
                $b.prop("disabled", false);
                checkinPhotoDataUrl = "";
                if (r && r.message && r.message.status === "success") {
                    showAlert(r.message.message, "success");
                    $("#passcode-result").addClass("d-none").empty();
                    loadGuardData();
                }
            },
            error: function () {
                $b.prop("disabled", false);
                enqueueAction("society_erp.www.guard.index.log_worker_gate_entry", { worker_pass_id: $b.data("id"), visitor_photo_data: photoData });
                checkinPhotoDataUrl = "";
                showAlert("🟠 Offline: Worker check-in queued and will sync automatically when online.", "warning");
                $("#passcode-result").addClass("d-none").empty();
            }
        });
    });

    $(document).on("click", ".btn-gate-status", function () {
        const $b = $(this);
        const docId = $b.data("id");
        const act = $b.data("action");
        const photoData = $b.data("use-checkin-photo") ? (checkinPhotoDataUrl || null) : null;
        frappe.call({
            method: "society_erp.www.guard.index.update_visitor_gate_status",
            args: { visitor_log_id: docId, action: act, visitor_photo_data: photoData },
            callback: function (r) {
                checkinPhotoDataUrl = "";
                if (r && r.message && r.message.status === "success") {
                    showAlert(r.message.message, "success");
                    $("#passcode-result").addClass("d-none").empty();
                    loadGuardData();
                }
            },
            error: function () {
                enqueueAction("society_erp.www.guard.index.update_visitor_gate_status", { visitor_log_id: docId, action: act, visitor_photo_data: photoData });
                checkinPhotoDataUrl = "";
                const v = (guardData.visitors || []).find(x => x.name === docId);
                if (v) v.status = act;
                saveGuardCache(guardData);
                updateSyncStatus(false);
                renderAll();
                showAlert(`🟠 Offline: Marked ${act} locally and queued for sync.`, "warning");
                $("#passcode-result").addClass("d-none").empty();
            }
        });
    });

    // Hydrate immediately from cache on boot, then sync live and every 60 seconds
    loadGuardCache();
    savePendingQueue(getPendingQueue());
    loadGuardData();
    setInterval(loadGuardData, 60000);
    window.addEventListener("online", loadGuardData);
});
