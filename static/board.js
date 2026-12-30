// Ask for fresh rows every two seconds and briefly highlight the teams that changed.
const list = document.getElementById("rows");
const lost = document.getElementById("lost");
const states = () => new Map([...list.querySelectorAll("[data-team]")].map((r) => [r.dataset.team, r.dataset.state]));

async function refresh() {
  try {
    const response = await fetch("?rows=1", { cache: "no-store" });
    if (!response.ok) throw new Error(response.status);
    const html = await response.text();
    const before = states();
    list.innerHTML = html;
    const after = states();
    for (const row of list.querySelectorAll("[data-team]")) {
      if (before.has(row.dataset.team) && before.get(row.dataset.team) !== row.dataset.state) row.classList.add("changed");
    }
    document.getElementById("count").textContent = [...after.values()].filter((s) => s.startsWith("Qualified")).length;
    document.getElementById("total").textContent = after.size;
    lost.classList.add("hidden");
  } catch {
    lost.classList.remove("hidden");
  }
  setTimeout(refresh, 2000);
}
setTimeout(refresh, 2000);
