const state = {
  projects: [],
  activeProjectId: null,
  overview: null,
  activeSprintId: null,
  board: null,
  role: "pm",
};

const $ = (id) => document.getElementById(id);

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function toast(msg, type = "info") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  $("toastContainer").appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

async function api(url, options = {}) {
  const opts = {
    headers: { "Content-Type": "application/json", "X-User-Role": state.role, ...(options.headers || {}) },
    ...options,
  };
  if (opts.body && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = data.error || `Request failed (${res.status})`;
    toast(err, "error");
    throw new Error(err);
  }
  return data;
}

function statusLabel(s) {
  if (s === "waiting_for_tests") return "Waiting for Tests";
  if (s === "verified") return "Verified";
  if (s === "failed") return "Failed";
  if (s === "passed") return "Passed";
  if (s === "not_run") return "Not Run";
  return s;
}

function openModal(title, html) {
  $("modalTitle").textContent = title;
  $("modalBody").innerHTML = html;
  $("modalBackdrop").classList.remove("hidden");
}

function closeModal() {
  $("modalBackdrop").classList.add("hidden");
  $("modalBody").innerHTML = "";
}

// ---------- Data Loading ----------

async function init() {
  const sess = await api("/api/session");
  state.role = sess.role;
  $("roleSelect").value = state.role;
  $("dbPill").textContent = `DB: ${sess.database}`;
  await loadProjects();
}

async function loadProjects(selectId = null) {
  state.projects = await api("/api/projects");
  const sel = $("projectSelect");
  sel.innerHTML = "";
  if (state.projects.length === 0) {
    $("emptyState").classList.remove("hidden");
    $("workspace").classList.add("hidden");
    state.activeProjectId = null;
    return;
  }
  $("emptyState").classList.add("hidden");
  $("workspace").classList.remove("hidden");

  for (const p of state.projects) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.name;
    sel.appendChild(opt);
  }

  const targetId =
    selectId ||
    (state.projects.some((p) => p.id === state.activeProjectId)
      ? state.activeProjectId
      : state.projects[0].id);

  state.activeProjectId = Number(targetId);
  sel.value = String(state.activeProjectId);
  await loadOverview();
}

async function loadOverview() {
  if (!state.activeProjectId) return;
  state.overview = await api(`/api/projects/${state.activeProjectId}/overview`);

  $("projectTitle").textContent = state.overview.project.name;
  $("projectDesc").textContent = state.overview.project.description || "No description";

  const sprints = state.overview.sprints;
  if (sprints.length > 0) {
    if (!sprints.some((s) => s.id === state.activeSprintId)) {
      const active = sprints.find((s) => s.state === "active") || sprints[0];
      state.activeSprintId = active.id;
    }
  } else {
    state.activeSprintId = null;
  }

  renderEpics();
  populateEpicFilter();
  renderRequirements();
  renderTestCases();
  renderSprints();
  renderHistory();
  await loadBoard();
}

async function loadBoard() {
  const sel = $("boardSprintSelect");
  sel.innerHTML = "";
  const sprints = state.overview?.sprints || [];

  if (sprints.length === 0) {
    $("boardSprintState").textContent = "No sprints";
    $("boardSprintState").className = "pill";
    $("boardSprintGoal").textContent = "Create a sprint and add requirements to see the live board.";
    $("boardStats").innerHTML = "";
    $("colWaiting").innerHTML = '<p class="muted">No sprint selected.</p>';
    $("colVerified").innerHTML = "";
    $("colFailed").innerHTML = "";
    $("countWaiting").textContent = "0";
    $("countVerified").textContent = "0";
    $("countFailed").textContent = "0";
    return;
  }

  for (const sp of sprints) {
    const opt = document.createElement("option");
    opt.value = sp.id;
    opt.textContent = sp.name;
    sel.appendChild(opt);
  }
  sel.value = String(state.activeSprintId);

  const board = await api(`/api/sprints/${state.activeSprintId}/board`);
  state.board = board;

  $("boardSprintState").textContent = board.sprint.state.toUpperCase();
  $("boardSprintState").className = `pill ${board.sprint.state}`;
  $("boardSprintGoal").textContent = board.sprint.goal || "";

  const s = board.summary;
  $("boardStats").innerHTML = `
    <div class="stat-card"><div class="stat-label">Total in Sprint</div><div class="stat-value">${s.total}</div></div>
    <div class="stat-card"><div class="stat-label">Verified</div><div class="stat-value" style="color:#6ee7b7">${s.verified}</div></div>
    <div class="stat-card"><div class="stat-label">Failed</div><div class="stat-value" style="color:#fca5a5">${s.failed}</div></div>
    <div class="stat-card"><div class="stat-label">Waiting for Tests</div><div class="stat-value" style="color:#fcd34d">${s.waiting_for_tests}</div></div>
    <div class="stat-card"><div class="stat-label">Pass Rate</div><div class="stat-value">${s.pass_rate}%</div></div>
  `;

  renderBoardColumn("colWaiting", "countWaiting", board.columns.waiting_for_tests);
  renderBoardColumn("colVerified", "countVerified", board.columns.verified);
  renderBoardColumn("colFailed", "countFailed", board.columns.failed);
}

function renderBoardColumn(containerId, countId, reqs) {
  $(countId).textContent = String(reqs.length);
  if (reqs.length === 0) {
    $(containerId).innerHTML = '<p class="muted">No requirements in this state.</p>';
    return;
  }
  $(containerId).innerHTML = reqs
    .map((r) => {
      const tcHtml =
        r.test_cases.length === 0
          ? '<div class="muted" style="margin-top:8px;">No linked test cases yet.</div>'
          : r.test_cases
              .map(
                (tc) => `
                <div class="row-gap" style="justify-content:space-between; margin-top:6px; padding-top:6px; border-top:1px solid var(--border);">
                  <div>
                    <span class="pill ${tc.latest_status}">${statusLabel(tc.latest_status)}</span>
                    <span style="font-size:0.85rem;">${esc(tc.title)}</span>
                  </div>
                  <button class="btn btn-primary btn-sm" onclick="openRunModal(${tc.id})">Run Test</button>
                </div>`
              )
              .join("");

      return `
        <div class="item-card">
          <div class="item-top">
            <div class="item-title">${esc(r.code)}: ${esc(r.title)}</div>
            <span class="pill ${r.priority}">${esc(r.priority)}</span>
          </div>
          <div class="item-meta">
            <span>Epic: ${esc(r.epic_title)}</span>
            <span>&bull; ${r.test_cases.length} test(s)</span>
          </div>
          ${tcHtml}
        </div>
      `;
    })
    .join("");
}

// ---------- Epics & Requirements ----------

function renderEpics() {
  const epics = state.overview.epics;
  if (epics.length === 0) {
    $("epicsList").innerHTML = '<p class="muted">No epics yet. Add an epic first.</p>';
    return;
  }
  $("epicsList").innerHTML = epics
    .map(
      (e) => `
      <div class="item-card" style="${e.archived ? "opacity:0.55" : ""}">
        <div class="item-top">
          <div class="item-title">${esc(e.title)}</div>
          <span class="pill ${e.priority}">${esc(e.priority)}</span>
        </div>
        ${e.description ? `<div class="muted" style="margin-top:4px">${esc(e.description)}</div>` : ""}
        <div class="item-actions">
          <button class="btn btn-ghost btn-sm" onclick="openEpicModal(${e.id})">Edit</button>
          <button class="btn btn-ghost btn-sm" onclick="toggleArchiveEpic(${e.id}, ${e.archived ? 0 : 1})">
            ${e.archived ? "Unarchive" : "Archive"}
          </button>
        </div>
      </div>`
    )
    .join("");
}

function populateEpicFilter() {
  const sel = $("filterEpic");
  const current = sel.value;
  sel.innerHTML = '<option value="">All Epics</option>';
  for (const e of state.overview.epics.filter((x) => !x.archived)) {
    const opt = document.createElement("option");
    opt.value = e.id;
    opt.textContent = e.title;
    sel.appendChild(opt);
  }
  sel.value = current;
}

function renderRequirements() {
  const epicId = $("filterEpic").value;
  const statusVal = $("filterStatus").value;
  const q = $("filterSearch").value.trim().toLowerCase();

  let reqs = state.overview.requirements;
  if (epicId) reqs = reqs.filter((r) => String(r.epic_id) === epicId);
  if (statusVal) reqs = reqs.filter((r) => r.derived_status === statusVal);
  if (q) {
    reqs = reqs.filter(
      (r) =>
        r.title.toLowerCase().includes(q) ||
        r.code.toLowerCase().includes(q) ||
        r.description.toLowerCase().includes(q) ||
        r.acceptance_criteria.toLowerCase().includes(q)
    );
  }

  if (reqs.length === 0) {
    $("requirementsList").innerHTML = '<p class="muted">No matching requirements.</p>';
    return;
  }

  $("requirementsList").innerHTML = reqs
    .map(
      (r) => `
      <div class="item-card">
        <div class="item-top">
          <div>
            <span class="pill">${esc(r.code)}</span>
            <span class="item-title" style="margin-left:6px">${esc(r.title)}</span>
          </div>
          <div class="row-gap">
            <span class="pill ${r.priority}">${esc(r.priority)}</span>
            <span class="pill ${r.derived_status}">${statusLabel(r.derived_status)}</span>
          </div>
        </div>
        <div class="item-meta">
          <span>Epic: <strong>${esc(r.epic_title)}</strong></span>
          <span>&bull; Linked Tests: <strong>${r.test_cases.length}</strong></span>
        </div>
        ${r.description ? `<p style="margin:8px 0 4px; font-size:0.9rem;">${esc(r.description)}</p>` : ""}
        ${
          r.acceptance_criteria
            ? `<div class="muted"><strong>Acceptance Criteria:</strong> ${esc(r.acceptance_criteria)}</div>`
            : ""
        }
        ${
          r.test_cases.length > 0
            ? `<div class="item-meta" style="margin-top:8px;">${r.test_cases
                .map((tc) => `<span class="pill ${tc.latest_status}">${esc(tc.title)}: ${statusLabel(tc.latest_status)}</span>`)
                .join("")}</div>`
            : ""
        }
        <div class="item-actions">
          <button class="btn btn-secondary btn-sm" onclick="openTestCaseModal(null, ${r.id})">+ Add Test Case</button>
          <button class="btn btn-ghost btn-sm" onclick="openReqModal(${r.id})">Edit</button>
          <button class="btn btn-danger btn-sm" onclick="deleteReq(${r.id})">Delete</button>
        </div>
      </div>`
    )
    .join("");
}

// ---------- Test Cases & Ordered Steps ----------

function renderTestCases() {
  const all = [];
  for (const r of state.overview.requirements) {
    for (const tc of r.test_cases) {
      all.push({ ...tc, req_code: r.code, req_title: r.title });
    }
  }
  if (all.length === 0) {
    $("testCasesList").innerHTML = '<p class="muted">No test cases yet. Create a test case linked to a requirement.</p>';
    return;
  }

  $("testCasesList").innerHTML = all
    .map(
      (tc) => `
      <div class="item-card">
        <div class="item-top">
          <div>
            <div class="item-title">${esc(tc.title)}</div>
            <div class="item-meta">Linked to: <strong>${esc(tc.req_code)} — ${esc(tc.req_title)}</strong></div>
          </div>
          <div class="row-gap">
            <span class="pill ${tc.latest_status}">${statusLabel(tc.latest_status)}</span>
            <button class="btn btn-primary btn-sm" onclick="openRunModal(${tc.id})">Run Test</button>
            <button class="btn btn-secondary btn-sm" onclick="copyTestCase(${tc.id})">Copy</button>
            <button class="btn btn-ghost btn-sm" onclick="openTestCaseModal(${tc.id})">Edit</button>
            <button class="btn btn-danger btn-sm" onclick="deleteTestCase(${tc.id})">Delete</button>
          </div>
        </div>
        ${tc.description ? `<p class="muted" style="margin:6px 0">${esc(tc.description)}</p>` : ""}
        <table class="steps-table">
          <thead><tr><th>#</th><th>Action</th><th>Expected Result</th><th style="width:140px">Order / Remove</th></tr></thead>
          <tbody>
            ${
              tc.steps.length === 0
                ? '<tr><td colspan="4" class="muted">No steps added yet.</td></tr>'
                : tc.steps
                    .map(
                      (st) => `
                      <tr>
                        <td>${st.step_order}</td>
                        <td>${esc(st.action)}</td>
                        <td>${esc(st.expected_result)}</td>
                        <td>
                          <button class="btn btn-ghost btn-sm" onclick="moveStep(${st.id}, 'up')">&uarr;</button>
                          <button class="btn btn-ghost btn-sm" onclick="moveStep(${st.id}, 'down')">&darr;</button>
                          <button class="btn btn-danger btn-sm" onclick="deleteStep(${st.id})">&times;</button>
                        </td>
                      </tr>`
                    )
                    .join("")
            }
          </tbody>
        </table>
        <div class="item-actions">
          <button class="btn btn-secondary btn-sm" onclick="openAddStepModal(${tc.id})">+ Add Step</button>
        </div>
      </div>`
    )
    .join("");
}

// ---------- Sprints ----------

function renderSprints() {
  const sprints = state.overview.sprints;
  const reqs = state.overview.requirements;
  if (sprints.length === 0) {
    $("sprintsList").innerHTML = '<p class="muted">No sprints yet. Create a sprint to plan requirements.</p>';
    return;
  }

  $("sprintsList").innerHTML = sprints
    .map(
      (sp) => `
      <div class="item-card">
        <div class="item-top">
          <div>
            <div class="item-title">${esc(sp.name)}</div>
            <div class="item-meta">
              <span>${esc(sp.goal || "No sprint goal")}</span>
              ${sp.start_date ? `<span>&bull; ${esc(sp.start_date)} to ${esc(sp.end_date)}</span>` : ""}
            </div>
          </div>
          <div class="row-gap">
            <select onchange="changeSprintState(${sp.id}, this.value)">
              <option value="planned" ${sp.state === "planned" ? "selected" : ""}>Planned</option>
              <option value="active" ${sp.state === "active" ? "selected" : ""}>Active</option>
              <option value="completed" ${sp.state === "completed" ? "selected" : ""}>Completed</option>
            </select>
            <button class="btn btn-primary btn-sm" onclick="openSprintBoard(${sp.id})">Open Board</button>
          </div>
        </div>
        <div style="margin-top:12px;">
          <div class="muted" style="margin-bottom:6px;"><strong>Requirements in this Sprint:</strong></div>
          ${
            reqs.length === 0
              ? '<div class="muted">Create requirements first to assign them to this sprint.</div>'
              : `<div class="stack">${reqs
                  .map((r) => {
                    const checked = sp.requirement_ids.includes(r.id);
                    return `
                      <label class="row-gap" style="cursor:pointer; font-size:0.88rem;">
                        <input type="checkbox" ${checked ? "checked" : ""} onchange="toggleSprintReq(${sp.id}, ${r.id}, this.checked)" />
                        <span><strong>${esc(r.code)}</strong> ${esc(r.title)}</span>
                        <span class="pill ${r.derived_status}">${statusLabel(r.derived_status)}</span>
                      </label>`;
                  })
                  .join("")}</div>`
          }
        </div>
      </div>`
    )
    .join("");
}

// ---------- History ----------

function renderHistory() {
  const hist = state.overview.history;
  if (hist.length === 0) {
    $("historyList").innerHTML = '<p class="muted">No test runs recorded yet.</p>';
    return;
  }

  $("historyList").innerHTML = hist
    .map(
      (run) => `
      <div class="item-card">
        <div class="item-top">
          <div>
            <span class="pill ${run.status}">${statusLabel(run.status)}</span>
            <strong style="margin-left:6px">${esc(run.test_case_title)}</strong>
            <span class="muted">(${esc(run.req_code)}: ${esc(run.req_title)})</span>
          </div>
          <div class="muted">${esc(run.executed_at)} &bull; Role: ${esc(run.executed_by.toUpperCase())}</div>
        </div>
        ${run.notes ? `<p class="muted" style="margin:6px 0">Notes: ${esc(run.notes)}</p>` : ""}
        <table class="steps-table">
          <thead><tr><th>#</th><th>Action</th><th>Result</th><th>Evidence / Note</th></tr></thead>
          <tbody>
            ${run.steps
              .map(
                (st) => `
                <tr>
                  <td>${st.step_order}</td>
                  <td>${esc(st.action)}</td>
                  <td><span class="pill ${st.result}">${statusLabel(st.result)}</span></td>
                  <td>${esc(st.evidence_note)}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`
    )
    .join("");
}

// ---------- Modals & Actions ----------

function openProjectModal(edit = false) {
  const p = edit ? state.overview.project : { name: "", description: "" };
  openModal(
    edit ? "Edit Project" : "New Project",
    `<form id="projectForm">
      <div class="form-group"><label>Project Name</label><input name="name" required value="${esc(p.name)}" placeholder="e.g., E-Commerce Checkout" /></div>
      <div class="form-group"><label>Description</label><textarea name="description" placeholder="Short goal of the project">${esc(p.description)}</textarea></div>
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">${edit ? "Save Changes" : "Create Project"}</button>
      </div>
    </form>`
  );
  $("projectForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const body = { name: fd.get("name"), description: fd.get("description") };
    if (edit) {
      await api(`/api/projects/${p.id}`, { method: "PUT", body });
      toast("Project updated", "success");
      closeModal();
      await loadProjects(p.id);
    } else {
      const created = await api("/api/projects", { method: "POST", body });
      toast("Project created", "success");
      closeModal();
      await loadProjects(created.id);
    }
  };
}

function openEpicModal(epicId = null) {
  const ep = epicId ? state.overview.epics.find((x) => x.id === epicId) : { title: "", description: "", priority: "High" };
  openModal(
    epicId ? "Edit Epic" : "New Epic",
    `<form id="epicForm">
      <div class="form-group"><label>Epic Title</label><input name="title" required value="${esc(ep.title)}" placeholder="e.g., User Authentication" /></div>
      <div class="form-group"><label>Priority</label>
        <select name="priority">
          ${["Critical", "High", "Medium", "Low"].map((pr) => `<option ${ep.priority === pr ? "selected" : ""}>${pr}</option>`).join("")}
        </select>
      </div>
      <div class="form-group"><label>Description</label><textarea name="description">${esc(ep.description)}</textarea></div>
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Epic</button>
      </div>
    </form>`
  );
  $("epicForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const body = {
      project_id: state.activeProjectId,
      title: fd.get("title"),
      description: fd.get("description"),
      priority: fd.get("priority"),
    };
    if (epicId) {
      await api(`/api/epics/${epicId}`, { method: "PUT", body });
      toast("Epic updated", "success");
    } else {
      await api("/api/epics", { method: "POST", body });
      toast("Epic created", "success");
    }
    closeModal();
    await loadOverview();
  };
}

async function toggleArchiveEpic(epicId, archived) {
  await api(`/api/epics/${epicId}/archive`, { method: "POST", body: { archived: Boolean(archived) } });
  toast(archived ? "Epic archived" : "Epic restored", "success");
  await loadOverview();
}

function openReqModal(reqId = null) {
  const activeEpics = state.overview.epics.filter((e) => !e.archived);
  if (activeEpics.length === 0) {
    toast("Create an Epic first before adding a Requirement.", "error");
    return;
  }
  const r = reqId
    ? state.overview.requirements.find((x) => x.id === reqId)
    : { epic_id: activeEpics[0].id, title: "", description: "", acceptance_criteria: "", priority: "High" };

  openModal(
    reqId ? "Edit Requirement" : "New Functional Requirement",
    `<form id="reqForm">
      <div class="form-group"><label>Epic</label>
        <select name="epic_id">${activeEpics.map((e) => `<option value="${e.id}" ${e.id === r.epic_id ? "selected" : ""}>${esc(e.title)}</option>`).join("")}</select>
      </div>
      <div class="form-group"><label>Title</label><input name="title" required value="${esc(r.title)}" placeholder="e.g., Reject invalid login password" /></div>
      <div class="form-group"><label>Priority</label>
        <select name="priority">${["Critical", "High", "Medium", "Low"].map((pr) => `<option ${r.priority === pr ? "selected" : ""}>${pr}</option>`).join("")}</select>
      </div>
      <div class="form-group"><label>Description</label><textarea name="description">${esc(r.description)}</textarea></div>
      <div class="form-group"><label>Acceptance Criteria</label><textarea name="acceptance_criteria" placeholder="Given / When / Then...">${esc(r.acceptance_criteria)}</textarea></div>
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Requirement</button>
      </div>
    </form>`
  );
  $("reqForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const body = {
      project_id: state.activeProjectId,
      epic_id: Number(fd.get("epic_id")),
      title: fd.get("title"),
      description: fd.get("description"),
      acceptance_criteria: fd.get("acceptance_criteria"),
      priority: fd.get("priority"),
    };
    if (reqId) {
      await api(`/api/requirements/${reqId}`, { method: "PUT", body });
      toast("Requirement updated", "success");
    } else {
      await api("/api/requirements", { method: "POST", body });
      toast("Requirement created", "success");
    }
    closeModal();
    await loadOverview();
  };
}

async function deleteReq(reqId) {
  if (!confirm("Delete this requirement and its linked test cases?")) return;
  await api(`/api/requirements/${reqId}`, { method: "DELETE" });
  toast("Requirement deleted", "success");
  await loadOverview();
}

function findTestCase(tcId) {
  for (const r of state.overview.requirements) {
    const found = r.test_cases.find((t) => t.id === tcId);
    if (found) return found;
  }
  return null;
}

function openTestCaseModal(tcId = null, preselectedReqId = null) {
  const reqs = state.overview.requirements;
  if (reqs.length === 0) {
    toast("Create a Requirement first before adding a Test Case.", "error");
    return;
  }
  const tc = tcId ? findTestCase(tcId) : { requirement_id: preselectedReqId || reqs[0].id, title: "", description: "" };
  openModal(
    tcId ? "Edit Test Case" : "New Test Case",
    `<form id="tcForm">
      ${
        tcId
          ? ""
          : `<div class="form-group"><label>Linked Requirement</label>
              <select name="requirement_id">${reqs.map((r) => `<option value="${r.id}" ${r.id === tc.requirement_id ? "selected" : ""}>${esc(r.code)}: ${esc(r.title)}</option>`).join("")}</select>
            </div>`
      }
      <div class="form-group"><label>Test Case Title</label><input name="title" required value="${esc(tc.title)}" placeholder="e.g., Test wrong password login error" /></div>
      <div class="form-group"><label>Description</label><textarea name="description">${esc(tc.description)}</textarea></div>
      ${
        tcId
          ? ""
          : `<div class="form-group"><label>Initial Steps (one per line, optional — format: Action | Expected Result)</label>
              <textarea name="initial_steps" placeholder="Open login page | Login form is visible&#10;Enter wrong password and click Sign In | Error message appears"></textarea>
            </div>`
      }
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Test Case</button>
      </div>
    </form>`
  );
  $("tcForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    if (tcId) {
      await api(`/api/test-cases/${tcId}`, {
        method: "PUT",
        body: { title: fd.get("title"), description: fd.get("description") },
      });
      toast("Test case updated", "success");
    } else {
      const rawSteps = String(fd.get("initial_steps") || "")
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) => {
          const [action, expected] = line.split("|").map((x) => x.trim());
          return { action, expected_result: expected || "" };
        });
      await api("/api/test-cases", {
        method: "POST",
        body: {
          requirement_id: Number(fd.get("requirement_id")),
          title: fd.get("title"),
          description: fd.get("description"),
          steps: rawSteps,
        },
      });
      toast("Test case created", "success");
    }
    closeModal();
    await loadOverview();
  };
}

async function copyTestCase(tcId) {
  await api(`/api/test-cases/${tcId}/copy`, { method: "POST" });
  toast("Test case copied with all steps", "success");
  await loadOverview();
}

async function deleteTestCase(tcId) {
  if (!confirm("Delete this test case?")) return;
  await api(`/api/test-cases/${tcId}`, { method: "DELETE" });
  toast("Test case deleted", "success");
  await loadOverview();
}

function openAddStepModal(tcId) {
  openModal(
    "Add Test Step",
    `<form id="stepForm">
      <div class="form-group"><label>Action</label><input name="action" required placeholder="e.g., Click Submit button" /></div>
      <div class="form-group"><label>Expected Result</label><input name="expected_result" placeholder="e.g., Confirmation message is shown" /></div>
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Add Step</button>
      </div>
    </form>`
  );
  $("stepForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    await api(`/api/test-cases/${tcId}/steps`, {
      method: "POST",
      body: { action: fd.get("action"), expected_result: fd.get("expected_result") },
    });
    toast("Step added", "success");
    closeModal();
    await loadOverview();
  };
}

async function moveStep(stepId, direction) {
  await api(`/api/steps/${stepId}/move`, { method: "POST", body: { direction } });
  await loadOverview();
}

async function deleteStep(stepId) {
  await api(`/api/steps/${stepId}`, { method: "DELETE" });
  await loadOverview();
}

function openSprintModal() {
  openModal(
    "New Sprint",
    `<form id="sprintForm">
      <div class="form-group"><label>Sprint Name</label><input name="name" required placeholder="e.g., Sprint 1" /></div>
      <div class="form-group"><label>Sprint Goal</label><input name="goal" placeholder="What should be verified in this sprint?" /></div>
      <div class="form-group"><label>Start Date</label><input type="date" name="start_date" /></div>
      <div class="form-group"><label>End Date</label><input type="date" name="end_date" /></div>
      <div class="form-group"><label>State</label>
        <select name="state"><option value="active">Active</option><option value="planned">Planned</option><option value="completed">Completed</option></select>
      </div>
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Create Sprint</button>
      </div>
    </form>`
  );
  $("sprintForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const created = await api("/api/sprints", {
      method: "POST",
      body: {
        project_id: state.activeProjectId,
        name: fd.get("name"),
        goal: fd.get("goal"),
        start_date: fd.get("start_date"),
        end_date: fd.get("end_date"),
        state: fd.get("state"),
      },
    });
    state.activeSprintId = created.id;
    toast("Sprint created", "success");
    closeModal();
    await loadOverview();
  };
}

async function changeSprintState(sprintId, newState) {
  await api(`/api/sprints/${sprintId}`, { method: "PUT", body: { state: newState } });
  toast(`Sprint state changed to ${newState}`, "success");
  await loadOverview();
}

async function toggleSprintReq(sprintId, reqId, checked) {
  if (checked) {
    await api(`/api/sprints/${sprintId}/requirements`, { method: "POST", body: { requirement_id: reqId } });
  } else {
    await api(`/api/sprints/${sprintId}/requirements/${reqId}`, { method: "DELETE" });
  }
  await loadOverview();
}

function openSprintBoard(sprintId) {
  state.activeSprintId = sprintId;
  switchTab("board");
  loadBoard();
}

function openRunModal(tcId) {
  const tc = findTestCase(tcId);
  if (!tc) return;
  if (tc.steps.length === 0) {
    toast("Add at least one step to this test case before running it.", "error");
    return;
  }

  openModal(
    `Run Test: ${tc.title}`,
    `<form id="runForm">
      <p class="muted" style="margin-top:0;">Mark each step as Passed, Failed, or Pending. If any step fails, both the test and requirement immediately become <strong>Failed</strong>.</p>
      ${tc.steps
        .map(
          (st) => `
          <div class="run-step-row">
            <div><strong>Step ${st.step_order}:</strong> ${esc(st.action)}</div>
            ${st.expected_result ? `<div class="muted">Expected: ${esc(st.expected_result)}</div>` : ""}
            <div class="step-radios">
              <label><input type="radio" name="step_${st.id}" value="passed" checked /> Passed</label>
              <label><input type="radio" name="step_${st.id}" value="failed" /> Failed</label>
              <label><input type="radio" name="step_${st.id}" value="pending" /> Pending</label>
            </div>
            <div style="margin-top:6px;">
              <input name="ev_${st.id}" placeholder="Optional evidence note or error message..." style="width:100%;" />
            </div>
          </div>`
        )
        .join("")}
      <div class="form-group"><label>Run Notes</label><textarea name="notes" placeholder="Optional summary of this test run..."></textarea></div>
      <div class="form-actions">
        <button type="button" class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Test Run</button>
      </div>
    </form>`
  );

  $("runForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const stepsPayload = tc.steps.map((st) => ({
      test_step_id: st.id,
      result: fd.get(`step_${st.id}`) || "pending",
      evidence_note: fd.get(`ev_${st.id}`) || "",
    }));
    const res = await api(`/api/test-cases/${tcId}/runs`, {
      method: "POST",
      body: {
        sprint_id: state.activeSprintId,
        notes: fd.get("notes") || "",
        steps: stepsPayload,
      },
    });
    toast(`Run saved: Test=${res.run.status.toUpperCase()} -> Requirement=${statusLabel(res.requirement_derived_status)}`, res.run.status === "failed" ? "error" : "success");
    closeModal();
    await loadOverview();
  };
}

function switchTab(tabName) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tabName));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
}

// ---------- Event Bindings ----------

$("navTabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".tab");
  if (!btn) return;
  switchTab(btn.dataset.tab);
});

$("projectSelect").addEventListener("change", (e) => {
  state.activeProjectId = Number(e.target.value);
  state.activeSprintId = null;
  loadOverview();
});

$("boardSprintSelect").addEventListener("change", (e) => {
  state.activeSprintId = Number(e.target.value);
  loadBoard();
});

$("roleSelect").addEventListener("change", async (e) => {
  const role = e.target.value;
  await api("/api/session", { method: "POST", body: { role } });
  state.role = role;
  toast(`Switched role to ${role.toUpperCase()}`, "info");
});

$("btnNewProject").onclick = () => openProjectModal(false);
$("btnEmptyCreate").onclick = () => openProjectModal(false);
$("btnEditProject").onclick = () => openProjectModal(true);
$("btnArchiveProject").onclick = async () => {
  if (!state.activeProjectId) return;
  if (!confirm("Archive this project?")) return;
  await api(`/api/projects/${state.activeProjectId}/archive`, { method: "POST", body: { archived: true } });
  toast("Project archived", "success");
  await loadProjects();
};

const handleSeed = async () => {
  const proj = await api("/api/seed", { method: "POST" });
  toast("Sample project loaded", "success");
  await loadProjects(proj.id);
};
$("btnSeedDemo").onclick = handleSeed;
$("btnEmptySeed").onclick = handleSeed;

$("btnNewEpic").onclick = () => openEpicModal(null);
$("btnNewReq").onclick = () => openReqModal(null);
$("btnNewTestCase").onclick = () => openTestCaseModal(null, null);
$("btnNewSprint").onclick = () => openSprintModal();
$("btnQuickSprint").onclick = () => openSprintModal();

$("filterEpic").onchange = renderRequirements;
$("filterStatus").onchange = renderRequirements;
$("filterSearch").oninput = renderRequirements;

$("modalClose").onclick = closeModal;
$("modalBackdrop").addEventListener("click", (e) => {
  if (e.target === $("modalBackdrop")) closeModal();
});

init();
