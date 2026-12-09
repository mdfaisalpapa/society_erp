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

        return Boolean(document.getElementById("kvc3-desk-resident-link"));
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
