/* Small, framework-free interactions. */
(function () {
    "use strict";

    // Mobile navigation toggle
    var toggle = document.querySelector(".nav-toggle");
    var nav = document.getElementById("main-nav");

    if (toggle && nav) {
        toggle.addEventListener("click", function () {
            var isOpen = nav.classList.toggle("open");
            toggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        });
    }


    // Dashboard sidebar (off-canvas on small screens)
    var sidebar = document.getElementById("sidebar");
    var sidebarToggle = document.querySelector(".sidebar-toggle");
    var sidebarClose = document.querySelector(".sidebar-close");
    var overlay = document.querySelector(".sidebar-overlay");

    if (sidebar && sidebarToggle && overlay) {
        var setSidebar = function (open) {
            sidebar.classList.toggle("open", open);
            overlay.hidden = !open;
            document.body.classList.toggle("nav-locked", open);
            sidebarToggle.setAttribute("aria-expanded", open ? "true" : "false");
            if (open && sidebarClose) {
                sidebarClose.focus();
            } else if (!open) {
                sidebarToggle.focus();
            }
        };

        sidebarToggle.addEventListener("click", function () {
            setSidebar(!sidebar.classList.contains("open"));
        });
        overlay.addEventListener("click", function () { setSidebar(false); });
        if (sidebarClose) {
            sidebarClose.addEventListener("click", function () { setSidebar(false); });
        }
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && sidebar.classList.contains("open")) {
                setSidebar(false);
            }
        });
        window.addEventListener("resize", function () {
            if (window.innerWidth > 900 && sidebar.classList.contains("open")) {
                sidebar.classList.remove("open");
                overlay.hidden = true;
                document.body.classList.remove("nav-locked");
                sidebarToggle.setAttribute("aria-expanded", "false");
            }
        });
    }

    // Dismiss flash messages
    document.querySelectorAll(".alert-close").forEach(function (button) {
        button.addEventListener("click", function () {
            var alert = button.closest(".alert");
            if (alert) {
                alert.remove();
            }
        });
    });

    // Auto-dismiss success messages after a short delay
    window.setTimeout(function () {
        document.querySelectorAll(".alert-success").forEach(function (alert) {
            alert.remove();
        });
    }, 7000);

    // Confirmation for actions such as deactivating an account
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
        form.addEventListener("submit", function (event) {
            if (!window.confirm(form.getAttribute("data-confirm"))) {
                event.preventDefault();
            }
        });
    });

    // Confirmation attached to a single submit button (e.g. Approve)
    document.querySelectorAll("button[data-confirm-message]").forEach(function (button) {
        button.addEventListener("click", function (event) {
            if (!window.confirm(button.getAttribute("data-confirm-message"))) {
                event.preventDefault();
            }
        });
    });
})();
