const state = {
  data: null,
};

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function populateLanguages(repos) {
  const select = document.getElementById("filter-language");
  const langs = [...new Set(repos.map((r) => r.language).filter(Boolean))].sort();
  langs.forEach((lang) => {
    const opt = document.createElement("option");
    opt.value = lang;
    opt.textContent = lang;
    select.appendChild(opt);
  });
}

function matchesSecurity(repo, secFilter) {
  if (!secFilter) return true;
  const sev = repo.dependabot_severities || {};
  const critHigh = (sev.critical || 0) + (sev.high || 0);
  if (secFilter === "critical_high") return critHigh > 0;
  if (secFilter === "codeql") return (repo.codeql_alerts || 0) > 0;
  if (secFilter === "clean") return repo.security_summary === "clean";
  return true;
}

function renderTable() {
  const repos = state.data?.repositories || [];
  const q = document.getElementById("filter-repo").value.trim().toLowerCase();
  const lang = document.getElementById("filter-language").value;
  const build = document.getElementById("filter-build").value;
  const sec = document.getElementById("filter-security").value;
  const prio = document.getElementById("filter-priority").value;
  const status = document.getElementById("filter-status").value;

  const filtered = repos.filter((r) => {
    if (q && !r.repository.toLowerCase().includes(q)) return false;
    if (lang && r.language !== lang) return false;
    if (build && r.build_status !== build) return false;
    if (!matchesSecurity(r, sec)) return false;
    if (prio && r.priority !== prio) return false;
    if (status && r.overall_status !== status) return false;
    return true;
  });

  const tbody = document.getElementById("repo-rows");
  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="10" class="empty">No repositories match the selected filters.</td></tr>';
    return;
  }

  tbody.innerHTML = filtered
    .map((r) => {
      const depsLabel = r.pending_dependencies > 0 ? `${r.pending_dependencies} open PR(s)` : "0";
      return `
        <tr>
          <td>
            <a href="${escapeHtml(r.url)}" target="_blank" rel="noopener">${escapeHtml(r.repository)}</a>
            <span class="subtext">${escapeHtml(r.priority)} priority</span>
          </td>
          <td>
            ${escapeHtml(r.language)}
            <span class="subtext">${escapeHtml(r.framework)}</span>
          </td>
          <td>${escapeHtml(r.build_status)}</td>
          <td>${escapeHtml(r.test_status)}</td>
          <td>${escapeHtml(r.security_summary)}</td>
          <td>${escapeHtml(depsLabel)}</td>
          <td>${escapeHtml(fmtDate(r.last_commit))}</td>
          <td>${escapeHtml(fmtDate(r.last_build))}</td>
          <td>${escapeHtml(fmtDate(r.last_health_check))}</td>
          <td><span class="badge badge-${escapeHtml(r.overall_status)}">${escapeHtml(r.overall_status)}</span></td>
        </tr>
      `;
    })
    .join("");
}

async function init() {
  const resp = await fetch("data.json", { cache: "no-store" });
  const data = await resp.json();
  state.data = data;

  const counts = data.status_counts || {};
  document.getElementById("count-green").textContent = counts.GREEN ?? 0;
  document.getElementById("count-yellow").textContent = counts.YELLOW ?? 0;
  document.getElementById("count-red").textContent = counts.RED ?? 0;
  document.getElementById("count-grey").textContent = counts.GREY ?? 0;
  document.getElementById("last-updated").textContent = `Last updated: ${fmtDate(data.generated_at)}`;

  const inv = data.inventory_summary || {};
  // Count what this page actually carries: private repositories are skipped by
  // collect_health.py, so the inventory's eligible count can be higher.
  const published = (data.repositories || []).length;
  const pill = document.getElementById("inventory-pill");
  pill.textContent = `Eligible: ${published} / Owned: ${inv.owned_repositories ?? "—"}`;
  pill.title = data.skipped_private_repositories
    ? `${published} public repositories shown; ${data.skipped_private_repositories} private repositories are not published.`
    : `${published} repositories shown.`;

  populateLanguages(data.repositories || []);
  renderTable();

  ["filter-repo", "filter-language", "filter-build", "filter-security", "filter-priority", "filter-status"].forEach(
    (id) => document.getElementById(id).addEventListener("input", renderTable)
  );

  document.querySelectorAll(".kpi-card").forEach((card) => {
    card.addEventListener("click", () => {
      const sel = document.getElementById("filter-status");
      const val = card.dataset.statusFilter;
      sel.value = sel.value === val ? "" : val;
      renderTable();
    });
  });

  document.getElementById("reset-filters").addEventListener("click", () => {
    ["filter-repo", "filter-language", "filter-build", "filter-security", "filter-priority", "filter-status"].forEach(
      (id) => { document.getElementById(id).value = ""; }
    );
    renderTable();
  });
}

init().catch((err) => {
  document.getElementById("repo-rows").innerHTML =
    `<tr><td colspan="10" class="empty">Failed to load data.json: ${escapeHtml(err.message)}</td></tr>`;
});
