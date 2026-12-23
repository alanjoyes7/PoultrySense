const find = (selector) => document.querySelector(selector);
const drawer = find("#drawer");
const toast = find("#toast");
let timer;
function notify(message) {
  clearTimeout(timer);
  document.body.append(toast);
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
