const paths = {
  home: "M3 10 12 3l9 7v11h-6v-7H9v7H3Z",
  drills: "M3 4h7a3 3 0 1 1 4 0h6v6a3 3 0 1 0 0 5v6h-6a3 3 0 1 0-5 0H3v-6a3 3 0 1 0 0-5Z",
  repertoire: "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  vision: "M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  play: "M6 3 21 12 6 21Z",
  analysis: "M3 20V4m0 8h9V4m0 8 8 8M9 4h6M16 20h4v-4",
  saved: "M6 3h12v18l-6-4-6 4Z",
  chats: "M3 4h18v13H9l-6 4ZM7 9h10M7 12h6",
  games: "M5 4h14v17H5ZM9 2h6v4H9ZM9 11h6m-6 5h4",
  insights: "M3 3h7v7H3ZM14 3h7v7h-7ZM3 14h7v7H3ZM14 14h7v7h-7Z",
  progress: "M3 20h18M5 16v-5m7 5V4m7 12V8",
  settings: "M3 6h6m4 0h8M3 12h12m4 0h2M3 18h3m4 0h11M9 4h4v4H9Zm6 6h4v4h-4Zm-9 6h4v4H6Z",
};
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[name]}"/></svg>`;
const rail = document.querySelector(".side");
const links = {};
for (const link of rail.querySelectorAll("a[data-route]")) {
  const name = link.dataset.route;
  links[name] = link;
  link.title = link.textContent.trim();
  link.setAttribute("aria-label", link.title);
  link.insertAdjacentHTML("afterbegin", icon(name));
}
const collapse = document.getElementById("collapse");
function setRail(compact) {
  rail.classList.toggle("compact", compact);
  collapse.textContent = compact ? "›" : "‹";
  collapse.setAttribute("aria-expanded", String(!compact));
}
setRail(localStorage.getItem("compact-rail") === "1");
collapse.onclick = () => {
  setRail(!rail.classList.contains("compact"));
  localStorage.setItem("compact-rail", rail.classList.contains("compact") ? "1" : "0");
};

const groups = {
  Home: ["home"], Train: ["drills", "repertoire", "vision"], Play: ["play"],
  Study: ["analysis", "saved", "chats"], Review: ["games", "insights", "progress"],
};
const bottom = document.getElementById("bottom-nav");
const menu = document.getElementById("destinations");
document.getElementById("preferences").innerHTML = icon("settings");
for (const [label, pages] of Object.entries(groups)) {
  const button = document.createElement(pages.length === 1 ? "a" : "button");
  // The icon sits in a pill (.bn-ic) that takes the brass tint on the current tab; Train carries the due count.
  const badge = label === "Train" ? `<span class="badge" id="due-badge-m" hidden></span>` : "";
  button.innerHTML = `<span class="bn-ic">${icon(pages[0])}${badge}</span>${label}`;
  button.dataset.group = label;
  if (pages.length === 1) button.href = links[pages[0]].hash;
  else {
    button.setAttribute("aria-haspopup", "dialog");
    button.onclick = () => {
      menu.setAttribute("aria-label", label);
      menu.innerHTML = `<div class="row"><h2>${label}</h2><button aria-label="Close">×</button></div>` + pages.map(page =>
        `<a href="${links[page].hash}">${icon(page)}${links[page].title}</a>`).join("");
      menu.showModal();
    };
  }
  bottom.append(button);
}
menu.onclick = event => {
  if (event.target === menu || event.target.closest("button,a")) menu.close();
};

const zen = document.getElementById("zen");
function focusMode(active) {
  document.body.classList.toggle("zen", active);
  zen.setAttribute("aria-pressed", String(active));
  zen.textContent = active ? "Exit focus" : "Focus";
}
zen.onclick = () => focusMode(!document.body.classList.contains("zen"));
export function updateWorkspace(name) {
  menu.close();
  for (const button of bottom.children) button.classList.toggle("on", groups[button.dataset.group].includes(name));
  if (document.body.classList.contains("zen") && !["game", "review", "drills", "play", "branches", "analysis", "lesson", "line", "openings"].includes(document.body.dataset.page)) focusMode(false);
  if (document.body.classList.contains("teacher-open") && !["game", "play", "analysis", "lesson", "openings", "repertoire"].includes(document.body.dataset.page)) document.getElementById("tc-close")?.click();
}
window.addEventListener("keydown", event => {
  if (event.ctrlKey || event.metaKey || event.altKey || event.target.closest("input, textarea, select, [contenteditable], dialog")) return;
  const key = event.key.toLowerCase();
  if (key === "z" && zen.offsetWidth) zen.click();
  if (key === "escape" && !document.body.classList.contains("teacher-open")) focusMode(false);
  if (key === "t" && document.getElementById("teacher-btn").offsetWidth) document.getElementById("teacher-btn").click();
  if (key === " " && document.getElementById("d-give")?.offsetWidth && !event.target.closest("button,a")) {
    event.preventDefault();
    document.getElementById("d-give").click();
  }
});

const view = document.getElementById("view");
const dock = new ResizeObserver(entries => {
  const panel = entries[0].target;
  if (!panel.isConnected) return;
  const width = document.documentElement.clientWidth - panel.getBoundingClientRect().left + 12;
  document.body.style.setProperty("--dock-width", `${Math.max(300, width)}px`);
});
function resizeWorkspace(width) {
  const value = Math.max(34, Math.min(72, width));
  view.style.setProperty("--board-share", `${value}%`);
  localStorage.setItem("board-share", String(value));
  view.querySelector(".divider")?.setAttribute("aria-valuenow", String(Math.round(value)));
}
new MutationObserver(() => {
  const workspace = view.querySelector(".boardpage");
  dock.disconnect();
  if (workspace?.children[1]) dock.observe(workspace.children[1]);
  if (!workspace || workspace.querySelector(".divider")) return;
  const divider = document.createElement("button");
  divider.className = "divider";
  divider.type = "button";
  divider.title = "Resize board · Double-click to reset";
  divider.setAttribute("aria-label", "Resize board");
  divider.setAttribute("role", "separator");
  divider.setAttribute("aria-orientation", "vertical");
  divider.setAttribute("aria-valuemin", "34");
  divider.setAttribute("aria-valuemax", "72");
  workspace.append(divider);
  resizeWorkspace(Number(localStorage.getItem("board-share")) || 61);
  divider.onpointerdown = event => divider.setPointerCapture(event.pointerId);
  divider.onpointermove = event => {
    if (!divider.hasPointerCapture(event.pointerId)) return;
    const box = workspace.getBoundingClientRect();
    resizeWorkspace(100 * (event.clientX - box.left - 16) / box.width);
  };
  divider.ondblclick = () => resizeWorkspace(61);
  divider.onkeydown = event => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    resizeWorkspace(Number(localStorage.getItem("board-share")) + (event.key === "ArrowLeft" ? -2 : 2));
  };
}).observe(view, { childList: true });
