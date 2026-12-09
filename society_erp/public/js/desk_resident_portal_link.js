(function () {
    function injectResidentPortalLink() {
        const nav = document.querySelector("header.navbar .navbar-nav") || document.querySelector(".navbar .navbar-nav");
        if (nav && !document.getElementById("kvc3-desk-resident-link")) {
            const li = document.createElement("li");
            li.className = "nav-item d-flex align-items-center mr-2";
            li.id = "kvc3-desk-resident-link";
            li.innerHTML = `<a href="/resident" class="btn btn-xs btn-default font-weight-bold" style="white-space:nowrap;" title="Back to Resident Portal">🏠 Resident Portal</a>`;
            nav.insertBefore(li, nav.firstChild);
        }

        const userMenu = document.getElementById("toolbar-user");
        if (userMenu && !document.getElementById("kvc3-desk-user-resident-link")) {
            const item = document.createElement("a");
            item.id = "kvc3-desk-user-resident-link";
            item.className = "dropdown-item";
            item.href = "/resident";
            item.textContent = "🏠 Resident Portal";
            userMenu.insertBefore(item, userMenu.firstChild);
        }

        // Mobile / Frappe v16 /desk fallback: floating pill above bottom bar
        if (!document.getElementById("kvc3-desk-resident-link") && !document.getElementById("kvc3-desk-floating-resident-link")) {
            const btn = document.createElement("a");
            btn.id = "kvc3-desk-floating-resident-link";
            btn.href = "/resident";
            btn.textContent = "🏠 Resident Portal";
            btn.style.cssText = "position:fixed;right:14px;bottom:68px;z-index:1050;background:#1a237e;color:#fff;padding:8px 14px;border-radius:999px;font-size:12px;font-weight:700;text-decoration:none;box-shadow:0 4px 12px rgba(0,0,0,0.22);";
            document.body.appendChild(btn);
        }

        return Boolean(document.getElementById("kvc3-desk-resident-link") || document.getElementById("kvc3-desk-floating-resident-link"));
    }

    let attempts = 0;
    const timer = setInterval(() => {
        attempts += 1;
        if (injectResidentPortalLink() || attempts >= 20) {
            clearInterval(timer);
        }
    }, 300);

    if (window.jQuery) {
        jQuery(document).on("toolbar_setup", injectResidentPortalLink);
    }
})();
