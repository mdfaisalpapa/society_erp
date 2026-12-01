// Copyright (c) 2026, Society ERP and contributors
// For license information, please see license.txt

frappe.ui.form.on("Bye-Law Clause", {
	refresh(frm) {
		if (!document.getElementById("byelaw-desk-styles")) {
			const style = document.createElement("style");
			style.id = "byelaw-desk-styles";
			style.textContent = `
				.byelaw-deviation { background-color: #fff3cd; color: #856404; padding: 1px 3px; border-radius: 3px; font-weight: 500; }
				.byelaw-subclause-deviated { border-left: 3px solid #f59e0b; padding-left: 8px; margin-bottom: 6px; }
				.byelaw-explanative { background-color: #e0f2fe; color: #075985; padding: 1px 3px; border-radius: 3px; font-weight: 500; }
				.byelaw-subclause-explanative { border-left: 3px solid #0284c7; padding-left: 8px; margin-bottom: 6px; }
				.byelaw-subclause-model { color: #64748b; margin-bottom: 6px; }
			`;
			document.head.appendChild(style);
		}
	},
});
