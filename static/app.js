// Ask before anything that removes data.
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!confirm(form.dataset.confirm)) event.preventDefault();
  });
});

// Shuffle proof: the server recalculates in random orders, then each square shows one real result.
const button = document.getElementById("shuffle");
if (button) {
  const squares = [...document.querySelectorAll("#squares span")];
  const result = document.getElementById("shuffle-result");
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

  button.addEventListener("click", async () => {
    button.disabled = true;
    result.textContent = "Shuffling…";
    result.className = "mt-4 min-h-6 font-semibold";
    squares.forEach((s) => {
      s.classList.remove("bg-good", "bg-bad");
      s.classList.add("bg-line");
    });
    try {
      const response = await fetch(button.dataset.url, { method: "POST" });
      if (!response.ok) throw new Error(response.status);
      const { runs } = await response.json();
      for (const [i, same] of runs.entries()) {
        squares[i].classList.replace("bg-line", same ? "bg-good" : "bg-bad");
        if (!still && i % 4 === 3) await new Promise(requestAnimationFrame);
      }
      const matches = runs.filter(Boolean).length;
      const all = matches === runs.length;
      result.textContent = all
        ? `Same result in all ${runs.length} orders.`
        : `Only ${matches} of ${runs.length} orders gave the same result.`;
      result.classList.add(all ? "text-good" : "text-bad");
    } catch {
      result.textContent = "The shuffle didn't run. Check that the app is still running, then try again.";
      result.classList.add("text-bad");
    }
    button.disabled = false;
  });
}

// Gate simulator: choosing a person fills in the venue and a time that fit their event.
document.querySelectorAll("form[data-gate]").forEach((form) => {
  const { participant_code: who, venue, scan_time: time } = form.elements;
  const hint = form.querySelector("[data-hint]");
  who.addEventListener("change", () => {
    const { venue: place, start, end } = who.selectedOptions[0].dataset;
    if (!place) {
      hint.textContent = "This code isn't registered, so the scan will be ignored.";
      return;
    }
    venue.value = place;
    if (time.value < start || time.value > end) time.value = start;
    hint.textContent = `Should scan at ${place}, ${start.slice(11)} to ${end.slice(11)}`;
  });
});
