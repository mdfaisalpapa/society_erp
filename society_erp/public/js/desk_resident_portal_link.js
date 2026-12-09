(function () {
    function injectResidentPortalLink() {
        if (document.getElementById("kvc3-desk-resident-link")) return;

        const nav = document.querySelector("header.navbar .navbar-nav");
        if (nav) {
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
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", () => setTimeout(injectResidentPortalLink, 300));
    } else {
        setTimeout(injectResidentPortalLink, 300);
    }

    if (window.frappe && frappe.router && frappe.router.on) {
        frappe.router.on("change", () => setTimeout(injectResidentPortalLink, 200));
    }
})();
