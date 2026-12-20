const find = (selector) => document.querySelector(selector);
const drawer = find("#drawer");
const demo = find("#demo");
const form = find("#demo form");
const confirmation = find("#demo p[hidden]");
const toast = find("#toast");
let timer;
function notify(message) {
  clearTimeout(timer);
  (demo.open ? demo : document.body).append(toast);
  toast.textContent = message;
  timer = setTimeout(() => (toast.textContent = ""), 3500);
}
function updateHeader() {
  find("header").classList.toggle("scrolled", scrollY > 20);
}
updateHeader();
addEventListener("scroll", updateHeader, { passive: true });
find("#menu").onclick = () => drawer.showModal();
drawer
  .querySelectorAll("a")
  .forEach((link) => (link.onclick = () => drawer.close()));
document.querySelectorAll(".close").forEach((button) => {
  button.onclick = () => button.closest("dialog").close();
});
const tracking = find("[role=switch]");
tracking.onclick = () =>
  tracking.setAttribute(
    "aria-checked",
    tracking.getAttribute("aria-checked") !== "true",
  );
const zoom = find("#zoom");
find("#expand").onclick = () => {
  const frame = find(".frame").cloneNode(true);
  if (tracking.getAttribute("aria-checked") === "false")
    frame.querySelectorAll(".tracking").forEach((el) => el.remove());
  zoom.append(frame);
  zoom.showModal();
};
zoom.onclose = () => zoom.querySelector(".frame")?.remove();
const steps = document.querySelectorAll(".steps button");
const scenes = document.querySelectorAll(".scene");
steps.forEach(
  (step, index) =>
    (step.onclick = () => {
      steps.forEach((button, i) => {
        button.setAttribute("aria-pressed", i === index);
        scenes[i].classList.toggle("active", i === index);
        scenes[i].setAttribute("aria-hidden", i !== index);
      });
    }),
);
find("#copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(location.origin + "/");
    notify("Site link copied");
  } catch {
    notify("Copy the site link from your address bar.");
  }
};
document.querySelectorAll("[data-demo]").forEach(
  (button) =>
    (button.onclick = () => {
      drawer.close();
      confirmation.hidden = true;
      form.hidden = false;
      find("[role=alert]").textContent = "";
      toast.textContent = "";
      demo.showModal();
      form.elements.name.focus();
    }),
);
form.onsubmit = async (event) => {
  event.preventDefault();
  const submit = form.querySelector("button");
  if (submit.disabled) return;
  const error = find("[role=alert]");
  error.textContent = "";
  submit.disabled = true;
  submit.textContent = "Saving…";
  try {
    const response = await fetch("/api/demo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
      signal: AbortSignal.timeout(30000),
    });
    if (!response.ok) {
      error.textContent =
        response.status === 429
          ? "Please wait a minute before trying again."
          : response.status === 422
            ? "Check your name and email address."
            : "Requests are unavailable. Please try later.";
      return;
    }
    form.reset();
    form.hidden = true;
    confirmation.hidden = false;
    if (demo.open) confirmation.focus();
    notify("Demo request saved");
  } catch {
    error.textContent = "Could not confirm receipt. Check your connection.";
  } finally {
    submit.textContent = "Send request";
    submit.disabled = false;
  }
};
if (
  "IntersectionObserver" in window &&
  matchMedia("(prefers-reduced-motion:no-preference)").matches
) {
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("reveal");
      observer.unobserve(entry.target);
    }
  });
  document
    .querySelectorAll("article,.stats div,.steps button,details")
    .forEach((el) => {
      el.style.animationDelay =
        Array.from(el.parentElement.children).indexOf(el) * 60 + "ms";
      observer.observe(el);
    });
}
if (new URLSearchParams(location.search).get("demo") === "1") {
  document.querySelector("header [data-demo]").click();
}
