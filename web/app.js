// LLM AI Gateway Dashboard - billing logic
// Prices are in RM per 1 million tokens.

const SST_RATE = 0.06;        // 6% Sales and Service Tax
const BATCH_DISCOUNT = 0.5;   // 50% off when using the Batch API
const MAX_USAGE = 1000000;    // upper limit per model (M tokens)

const MODELS = [
  { id: "gpt-5-pro",   name: "GPT-5 Pro",    provider: "OpenAI",       price: 60.00 },
  { id: "gpt-5",       name: "GPT-5",        provider: "OpenAI",       price: 25.00 },
  { id: "gpt-5-mini",  name: "GPT-5 mini",   provider: "OpenAI",       price: 5.00 },
  { id: "gpt-5-nano",  name: "GPT-5 nano",   provider: "OpenAI",       price: 1.00 },
  { id: "gpt-4-1",     name: "GPT-4.1",      provider: "Azure OpenAI", price: 18.00 },
  { id: "gpt-4o",      name: "GPT-4o",       provider: "Azure OpenAI", price: 20.00 },
  { id: "gpt-4o-mini", name: "GPT-4o mini",  provider: "Azure OpenAI", price: 2.50 },
  { id: "o4-mini",     name: "o4-mini",      provider: "OpenAI",       price: 9.00 }
];

const rm = (cents) =>
  "RM " + (cents / 100).toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function buildRows() {
  const tbody = document.getElementById("model-rows");
  MODELS.forEach((m, i) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="muted">${i + 1}</td>
      <td class="model-name">${m.name}</td>
      <td><span class="provider ${m.provider === "OpenAI" ? "openai" : "azure"}">${m.provider}</span></td>
      <td class="num">RM ${m.price.toFixed(2)}</td>
      <td class="num">
        <input type="text" inputmode="decimal" id="usage-${m.id}" name="usage-${m.id}"
               class="usage-input" placeholder="0" autocomplete="off" aria-label="Usage for ${m.name}">
      </td>
      <td class="center">
        <input type="checkbox" id="batch-${m.id}" class="batch-box" aria-label="Batch API for ${m.name}">
      </td>`;
    tbody.appendChild(tr);
  });
}

// Returns a number, or null if the value is not a valid non-negative number.
function parseUsage(raw) {
  const text = raw.trim();
  if (text === "") return 0;
  if (!/^\d+(\.\d+)?$/.test(text)) return null;
  return parseFloat(text);
}

function showError(msg) {
  const el = document.getElementById("error-msg");
  el.textContent = msg;
  el.hidden = false;
  document.getElementById("summary-card").hidden = true;
}

function clearError() {
  const el = document.getElementById("error-msg");
  el.textContent = "";
  el.hidden = true;
  document.querySelectorAll(".usage-input").forEach((i) => i.classList.remove("invalid"));
}

function calculate(event) {
  event.preventDefault();
  clearError();

  const lines = [];
  for (const m of MODELS) {
    const input = document.getElementById(`usage-${m.id}`);
    const usage = parseUsage(input.value);

    if (usage === null) {
      input.classList.add("invalid");
      showError(`Invalid usage for ${m.name}: please enter a positive number (e.g. 12.5).`);
      input.focus();
      return;
    }
    if (usage > MAX_USAGE) {
      input.classList.add("invalid");
      showError(`Usage for ${m.name} is too large (maximum ${MAX_USAGE.toLocaleString()} M tokens).`);
      input.focus();
      return;
    }
    if (usage > 0) {
      const batch = document.getElementById(`batch-${m.id}`).checked;
      const rate = batch ? m.price * BATCH_DISCOUNT : m.price;
      // work in cents to avoid floating point errors
      const costCents = Math.round(usage * rate * 100);
      lines.push({ model: m, usage, batch, costCents });
    }
  }

  if (lines.length === 0) {
    showError("Please enter usage for at least one model.");
    return;
  }

  const subtotal = lines.reduce((sum, l) => sum + l.costCents, 0);
  const sst = Math.round(subtotal * SST_RATE);
  const total = subtotal + sst;

  renderSummary(lines, subtotal, sst, total);
}

function renderSummary(lines, subtotal, sst, total) {
  const tbody = document.getElementById("summary-rows");
  tbody.innerHTML = "";
  lines.forEach((l) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="model-name">${l.model.name}</td>
      <td>${l.model.provider}</td>
      <td class="num">${l.usage.toLocaleString("en-MY")}</td>
      <td class="num">RM ${l.model.price.toFixed(2)}</td>
      <td class="center">${l.batch ? '<span class="tag on">Yes</span>' : '<span class="tag">No</span>'}</td>
      <td class="num">${rm(l.costCents).replace("RM ", "")}</td>`;
    tbody.appendChild(tr);
  });

  document.getElementById("subtotal").textContent = rm(subtotal);
  document.getElementById("sst").textContent = rm(sst);
  document.getElementById("total-amount").textContent = rm(total);

  const card = document.getElementById("summary-card");
  card.hidden = false;
  card.scrollIntoView({ behavior: "smooth", block: "start" });
}

function resetForm() {
  document.getElementById("usage-form").reset();
  clearError();
  document.getElementById("summary-card").hidden = true;
}

document.addEventListener("DOMContentLoaded", () => {
  buildRows();
  document.getElementById("usage-form").addEventListener("submit", calculate);
  document.getElementById("reset-btn").addEventListener("click", resetForm);
  document.getElementById("batch-all").addEventListener("change", (e) => {
    document.querySelectorAll(".batch-box").forEach((b) => (b.checked = e.target.checked));
  });
});
