"use strict";
const menu = document.querySelector("#menu");
const mobileLayout = window.matchMedia("(max-width: 1000px)");
const workspace = document.querySelector(".workspace");
const revealCurrentLink = () => {
  const link = document.querySelector("#workspace-nav [aria-current]");
  if (link) link.scrollIntoView({ block: "nearest" });
};
function toggleMenu(open) {
  document.body.classList.toggle("menu-open", open);
  menu?.setAttribute("aria-expanded", String(open));
  if (workspace) workspace.inert = open;
  if (open) {
    revealCurrentLink();
    document.querySelector("aside [data-close]").focus();
  } else if (mobileLayout.matches) menu?.focus();
}
if (menu) {
  if (!mobileLayout.matches) revealCurrentLink();
  mobileLayout.addEventListener("change", () => {
    if (document.body.classList.contains("menu-open")) toggleMenu(false);
    if (!mobileLayout.matches) revealCurrentLink();
  });
}
menu?.addEventListener("click", () => toggleMenu(true));
document
  .querySelectorAll("[data-close]")
  .forEach((el) => el.addEventListener("click", () => toggleMenu(false)));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("menu-open"))
    toggleMenu(false);
});
document
  .querySelectorAll("[data-dismiss]")
  .forEach((el) =>
    el.addEventListener("click", () => el.parentElement.remove()),
  );
document.querySelectorAll("[data-confirm]").forEach((form) =>
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  }),
);

// Preview only. The server rechecks the request and balance inside a transaction.
const requestForm = document.querySelector("#request-form");
if (requestForm) {
  const holidays = new Set(
    JSON.parse(document.querySelector("#holidays").textContent),
  );
  const allowances = JSON.parse(
    document.querySelector("#allowances").textContent,
  );
  const { start, end, kind } = requestForm.elements;
  const message = document.querySelector("#estimate");
  const yearLabel = document.querySelector("#year");
  const thisYear = start.min.slice(0, 4);
  function estimate() {
    const year = start.value.slice(0, 4) || thisYear;
    const values = allowances[year];
    if (!values) {
      message.textContent = "Choose this year or next year.";
      return;
    }
    yearLabel.textContent = year;
    values.forEach((item) => {
      const row = document.querySelector('[data-balance="' + item.kind + '"]');
      row.textContent = item.left + " / " + item.total;
    });
    const remaining = values.find((b) => b.kind === kind.value).left;
    if (!start.value || !end.value) {
      message.textContent = "Select dates to calculate working days.";
    } else if (end.value < start.value) {
      message.textContent = "End date must be on or after the start date.";
    } else if (end.value.slice(0, 4) !== year) {
      message.textContent = "Split your dates into one request per year.";
    } else {
      let days = 0;
      for (
        let d = new Date(start.value);
        d <= new Date(end.value);
        d.setUTCDate(d.getUTCDate() + 1)
      ) {
        if (d.getUTCDay() % 6 && !holidays.has(d.toISOString().slice(0, 10)))
          days++;
      }
      message.textContent = !days
        ? "Include at least one working day."
        : days +
          " working day" +
          (days === 1 ? "" : "s") +
          " · " +
          (days > remaining
            ? "Exceeds your available balance."
            : remaining - days + " days remaining after this request.");
    }
  }
  start.addEventListener("change", () => {
    if (start.value && end.value < start.value) end.value = start.value;
    estimate();
  });
  requestForm.addEventListener("input", estimate);
  estimate();
}
document
  .querySelector("[data-print]")
  ?.addEventListener("click", () => window.print());

// Preview changes in the current tab. Django persists them only after Save.
const preferences = document.querySelector("#preferences");
if (preferences) {
  const fields = preferences.elements;
  const hint = document.querySelector("#save-hint");
  const initialHint = hint.textContent;
  const saved = () =>
    [
      fields.theme.value,
      fields.compact.checked,
      fields.start_page.value,
      fields.week_start.value,
    ].join("|");
  const baseline = saved();
  function preview() {
    const media = {
      light: "not all",
      dark: "screen",
      system: "screen and (prefers-color-scheme: dark)",
    };
    document.querySelector("#night-mode").media =
      media[fields.theme.value] || "not all";
    document.documentElement.dataset.spacing = fields.compact.checked
      ? "compact"
      : "regular";
    const dirty = saved() !== baseline;
    document.querySelector("#discard").hidden = !dirty;
    hint.textContent = dirty ? "You have unsaved changes." : initialHint;
  }
  preferences.addEventListener("change", preview);
  preferences.addEventListener("reset", () => setTimeout(preview, 0));
  window.addEventListener("pageshow", preview);
}
