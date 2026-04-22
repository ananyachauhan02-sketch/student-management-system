(() => {
  const form = document.getElementById("student-filters");
  const tbody = document.getElementById("students-tbody");
  const resetBtn = document.getElementById("reset-btn");

  if (!form || !tbody) return;

  const buildRow = (s) => {
    const tr = document.createElement("tr");
    const cls = `${s.class_name ?? ""} ${s.class_section ?? ""}`.trim();
    tr.innerHTML = `
      <td>${escapeHtml(s.student_uid)}</td>
      <td>${escapeHtml(s.full_name)}</td>
      <td>${escapeHtml(cls)}</td>
      <td>${escapeHtml(s.roll_no ?? "-")}</td>
      <td>${escapeHtml(s.result_status ?? "-")}</td>
      <td>${escapeHtml(s.overall_grade ?? "-")}</td>
      <td>${escapeHtml(s.status)}</td>
      <td>${escapeHtml(s.enrollment_date)}</td>
      <td><a class="btn btn-outline btn-sm" href="/students/${s.id}">View</a></td>
    `;
    return tr;
  };

  const escapeHtml = (v) => {
    const s = String(v ?? "");
    return s
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  };

  const load = async () => {
    const fd = new FormData(form);
    const params = new URLSearchParams();
    for (const [k, v] of fd.entries()) {
      if (v) params.set(k, v.toString());
    }

    tbody.innerHTML = `<tr><td colspan="9">Loading…</td></tr>`;
    const res = await fetch(`/api/students?${params.toString()}`, {
      headers: { "Accept": "application/json" },
    });
    const data = await res.json();
    const items = data.items ?? [];

    tbody.innerHTML = "";
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="9">No students found.</td></tr>`;
      return;
    }
    for (const s of items) {
      tbody.appendChild(buildRow(s));
    }
  };

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    load();
  });

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      form.reset();
      load();
    });
  }

  load();
})();
