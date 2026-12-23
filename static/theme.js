// Apply the device's choice before styles load, even on a cold start.
(() => {
  const palettes = ["Lagoon", "Glacier", "Amber"];
  const root = document.documentElement;
  const key = "poultry.appearance";
  let choice;
  try { choice = localStorage.getItem(key); } catch { /* Private storage may be disabled. */ }
  root.dataset.theme = palettes.includes(choice) ? choice : palettes[0];

  document.addEventListener("DOMContentLoaded", () => {
    const picker = document.querySelector(".appearance");
    if (!picker) return;
    picker.innerHTML = `
      <button type="button" class="theme-trigger" aria-label="Change theme"
        aria-expanded="false" aria-controls="themes">
        <i class="lens" aria-hidden="true"></i><span></span>
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg>
      </button>
      <div id="themes" role="group" aria-label="Choose a theme" hidden>
        <strong>Appearance</strong>
        ${palettes.map(name => `
          <button type="button" data-theme="${name}" aria-pressed="false">
            <i class="lens" aria-hidden="true"></i>${name} glass
          </button>`).join("")}
      </div>`;
    const trigger = picker.querySelector(".theme-trigger");
    const panel = picker.querySelector("#themes");
    const options = panel.querySelectorAll("button");
    function show(open) {
      panel.hidden = !open;
      trigger.setAttribute("aria-expanded", String(open));
    }
    function update(name) {
      root.dataset.theme = name;
      trigger.querySelector("span").textContent = name;
      trigger.title = name + " glass · Change theme";
      for (const b of options) b.setAttribute("aria-pressed", String(name === b.dataset.theme));
    }
    update(root.dataset.theme);
    trigger.onclick = () => show(panel.hidden);
    for (const b of options) {
      b.onclick = () => {
        update(b.dataset.theme);
        try { localStorage.setItem(key, b.dataset.theme); } catch { /* Session only. */ }
        show(false);
        trigger.focus({preventScroll:true});
      };
    }
    picker.addEventListener("keydown", e => {
      if (e.key === "Escape" && !panel.hidden) {
        show(false);
        trigger.focus({preventScroll:true});
      }
    });
    for (const event of ["click", "focusin"]) {
      document.addEventListener(event, e => {
        if (!panel.hidden && !picker.contains(e.target)) show(false);
      });
    }
    window.addEventListener("storage", e => {
      if (e.key === key && palettes.includes(e.newValue)) update(e.newValue);
    });
  });
})();
