// Minimal client-side UX helpers for LifeLink

document.addEventListener("DOMContentLoaded", () => {
  // Confirm prompts for destructive actions (e.g., hard delete or account toggle)
  document.querySelectorAll("[data-confirm]").forEach((el) => {
    el.addEventListener("click", (event) => {
      const message = el.getAttribute("data-confirm");
      if (message && !window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  // Set default date inputs with data-default-today="true" if empty
  const today = new Date().toISOString().split("T")[0];
  document.querySelectorAll('input[type="date"][data-default-today="true"]').forEach((input) => {
    if (!input.value) {
      input.value = today;
    }
  });
});
