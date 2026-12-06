const state = {
  theme: localStorage.getItem("autoswe_theme") || "system",
  role: sessionStorage.getItem("autoswe_role") || "admin",
  bearerToken: sessionStorage.getItem("autoswe_token") || "",
  llmProvider: sessionStorage.getItem("autoswe_llm_provider") || "deterministic",
  llmModel: sessionStorage.getItem("autoswe_llm_model") || "gemini-2.5-flash",
  llmApiKey: sessionStorage.getItem("autoswe_llm_key") || "",
  runtimeConfig: null,
  projects: [],
  selectedProjectId: null,
  selectedProjectDetail: null,
  tasks: [],
  selectedTask: null,
  jobs: [],
  lastFailedJobs: new Set(),
  evaluations: [],
  pollTimer: null,
  lastModalTrigger: null,
  fpProjects: "",
  fpJobs: "",
  fpTasks: "",
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function applyTheme(choice) {
  state.theme = choice;
  localStorage.setItem("autoswe_theme", choice);
  const root = document.documentElement;
  if (choice === "dark" || choice === "light") {
    root.setAttribute("data-theme", choice);
  } else {
    root.removeAttribute("data-theme");
  }
  const effectiveDark =
    choice === "dark" || (choice === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  $("themeIconSun").classList.toggle("hidden", !effectiveDark);
  $("themeIconMoon").classList.toggle("hidden", effectiveDark);
}

function toast(msg, kind = "info") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.setAttribute("role", kind === "err" ? "alert" : "status");
  el.textContent = msg;
  $("toastStack").appendChild(el);
  if (kind !== "err") {
    setTimeout(() => el.remove(), 4800);
  } else {
    setTimeout(() => el.remove(), 7500);
  }
}

function setLoading(btn, isLoading, busyLabel = "Working...") {
  if (!btn) return;
  if (isLoading) {
    btn.dataset.origLabel = btn.textContent;
    btn.textContent = busyLabel;
    btn.setAttribute("aria-busy", "true");
    btn.disabled = true;
  } else {
    if (btn.dataset.origLabel) btn.textContent = btn.dataset.origLabel;
    btn.removeAttribute("aria-busy");
    btn.disabled = false;
  }
}

function openModal(modalId, triggerEl = null) {
  state.lastModalTrigger = triggerEl || document.activeElement;
  const dlg = $(modalId);
  dlg.showModal();
  const focusTarget = dlg.querySelector("input, select, textarea, button:not(.close-modal)");
  if (focusTarget) focusTarget.focus();
}

function closeModal(modalId) {
  const dlg = $(modalId);
  if (dlg.open) dlg.close();
  if (state.lastModalTrigger && typeof state.lastModalTrigger.focus === "function") {
    state.lastModalTrigger.focus();
    state.lastModalTrigger = null;
  }
}

function buildHeaders(extra = {}) {
  const headers = { "Content-Type": "application/json", ...extra };
  if (state.bearerToken) {
    headers["Authorization"] = `Bearer ${state.bearerToken}`;
  } else {
    headers["X-AutoSWE-Role"] = state.role;
  }
  return headers;
}

async function apiFetch(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: buildHeaders(options.headers || {}),
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    if (res.status === 401) {
      updateAuthUI();
      openModal("authModal");
    }
    const errMsg = data?.error?.message || data?.detail || `HTTP ${res.status}`;
    throw new Error(errMsg);
  }
  return data;
}

function stateBadgeClass(s) {
  const val = String(s || "").toLowerCase();
  if (val === "approved" || val === "succeeded" || val === "passed" || val === "valid") return "badge-success";
  if (val === "rejected" || val === "failed" || val === "error" || val === "cancelled") return "badge-error";
  if (val === "needs_review" || val === "running" || val === "queued") return "badge-warning";
  return "badge-info";
}

function updateAuthUI() {
  if (state.bearerToken) {
    $("authDot").className = "status-dot token";
    $("authBtnLabel").textContent = "Auth: Bearer Token";
    $("roleSelect").disabled = true;
  } else {
    $("authDot").className = "status-dot";
    $("authBtnLabel").textContent = state.runtimeConfig?.auth_required ? "Auth Required" : "Auth: Local Dev";
    $("roleSelect").disabled = false;
  }
}

function updateEngineUI() {
  const labelMap = {
    deterministic: "Deterministic AST",
    gemini: `Gemini (${state.llmModel})`,
    openai: `OpenAI (${state.llmModel})`,
    anthropic: `Anthropic (${state.llmModel})`,
  };
  $("engineSummaryText").textContent = labelMap[state.llmProvider] || state.llmProvider;
  $("llmProviderSelect").value = state.llmProvider;
  $("llmModelInput").value = state.llmModel;
}

async function checkHealth() {
  try {
    const [h, r, cfg] = await Promise.all([
      fetch("/healthz").then((x) => x.json()),
      fetch("/readyz").then((x) => x.json()),
      fetch("/api/v1/config").then((x) => x.json()),
    ]);
    state.runtimeConfig = cfg;
    const isOk = h.status === "ok" && r.status === "ready";
    $("healthDot").className = `status-dot ${isOk ? "ok" : "err"}`;
    $("healthText").textContent = isOk ? `Ready (${cfg.env})` : "Degraded";
    if (cfg.auth_required && !state.bearerToken) {
      $("authModeHint").textContent = "Server requires Bearer authentication (AUTOSWE_AUTH_REQUIRED=true).";
    }
    const envProv = cfg.configured_env_providers || {};
    $("envProvidersStatus").textContent =
      `Server Env Keys — Gemini: ${envProv.gemini ? "Yes" : "No"} · OpenAI: ${envProv.openai ? "Yes" : "No"} · Anthropic: ${envProv.anthropic ? "Yes" : "No"}`;
    updateAuthUI();
  } catch {
    $("healthDot").className = "status-dot err";
    $("healthText").textContent = "Offline";
  }
}

async function loadProjects() {
  const data = await apiFetch("/api/v1/projects");
  state.projects = data.projects || [];
  if (!state.projects.some((p) => p.project_id === state.selectedProjectId)) {
    state.selectedProjectId = state.projects[0]?.project_id || null;
  }
  const fp = JSON.stringify({ sel: state.selectedProjectId, list: state.projects });
  if (fp !== state.fpProjects) {
    state.fpProjects = fp;
    renderProjects();
  }
  if (state.selectedProjectId) {
    await loadProjectDetail(state.selectedProjectId);
  } else {
    renderProjectMeta(null);
  }
}

function renderProjects() {
  const box = $("projectsList");
  if (!state.projects.length) {
    box.innerHTML = `<div class="empty-inline">No repositories yet. Click <strong>+ Ingest</strong>.</div>`;
    return;
  }
  box.innerHTML = state.projects
    .map((p) => {
      const active = p.project_id === state.selectedProjectId ? "active" : "";
      const commit = p.latest_commit ? p.latest_commit.slice(0, 8) : "unpinned";
      return `
        <div class="nav-item-card ${active}" data-project-id="${escapeHtml(p.project_id)}" tabindex="0" role="button">
          <div style="min-width:0">
            <div class="nav-item-title truncate">${escapeHtml(p.name)}</div>
            <div class="nav-item-sub data-md">${escapeHtml(p.source_type)} · ${escapeHtml(commit)} · ${p.task_count} tasks</div>
          </div>
          <button class="btn btn-ghost btn-sm del-proj-btn" data-del-id="${escapeHtml(p.project_id)}" aria-label="Delete project ${escapeHtml(p.name)}" type="button">✕</button>
        </div>
      `;
    })
    .join("");

  box.querySelectorAll(".nav-item-card").forEach((el) => {
    const activate = async (e) => {
      if (e.target.closest(".del-proj-btn")) return;
      state.selectedProjectId = el.dataset.projectId;
      renderProjects();
      await loadProjectDetail(state.selectedProjectId);
      await loadTasks();
    };
    el.addEventListener("click", activate);
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate(e);
      }
    });
  });

  box.querySelectorAll(".del-proj-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const pid = btn.dataset.delId;
      try {
        await apiFetch(`/api/v1/projects/${pid}`, { method: "DELETE" });
        toast("Project archived.", "ok");
        if (state.selectedProjectId === pid) state.selectedProjectId = null;
        await loadProjects();
        await loadTasks();
      } catch (err) {
        toast(err.message, "err");
      }
    });
  });
}

async function loadProjectDetail(projectId) {
  try {
    const detail = await apiFetch(`/api/v1/projects/${projectId}`);
    state.selectedProjectDetail = detail;
    renderProjectMeta(detail);
  } catch {
    state.selectedProjectDetail = null;
    renderProjectMeta(null);
  }
}

function renderProjectMeta(detail) {
  const hasProj = Boolean(detail);
  $("resolveRevBtn").disabled = !hasProj;
  $("detectEnvBtn").disabled = !hasProj;
  $("generateBtn").disabled = !hasProj;

  if (!detail) {
    $("selectedProjectSub").textContent = "Select a repository above";
    $("metaCommit").textContent = "--";
    $("metaRuntime").textContent = "--";
    $("metaLicense").textContent = "--";
    return;
  }

  $("selectedProjectSub").textContent = `${detail.name} (${detail.source_locator})`;
  $("selectedProjectSub").title = detail.source_locator;
  const rev = detail.revisions?.[0];
  const env = detail.environments?.[0];
  $("metaCommit").textContent = rev ? rev.commit_sha.slice(0, 10) : "unpinned";
  $("metaRuntime").textContent = env ? `${env.runtime_name} ${env.runtime_version}` : "undetected";
  $("metaLicense").textContent = rev ? rev.license_status : "--";
}

async function loadJobs() {
  const data = await apiFetch("/api/v1/jobs");
  state.jobs = data.jobs || [];
  for (const j of state.jobs) {
    if (j.state === "failed" && !state.lastFailedJobs.has(j.job_id)) {
      state.lastFailedJobs.add(j.job_id);
      if (j.error_message) {
        toast(`Job ${j.job_type} failed: ${j.error_message}`, "err");
      }
    }
  }
  const jobFp = JSON.stringify(state.jobs);
  if (jobFp !== state.fpJobs) {
    state.fpJobs = jobFp;
    renderJobs();
  }
  const hasActive = state.jobs.some((j) => j.state === "queued" || j.state === "running");
  if (hasActive && !state.pollTimer) {
    state.pollTimer = setInterval(async () => {
      await loadJobs();
      await loadProjects();
      await loadTasks();
      await loadEvaluations();
    }, 1800);
  } else if (!hasActive && state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function renderJobs() {
  const box = $("jobsList");
  if (!state.jobs.length) {
    box.innerHTML = `<div class="empty-inline">No background jobs yet.</div>`;
    return;
  }
  box.innerHTML = state.jobs
    .slice(0, 10)
    .map((j) => {
      const canCancel = j.state === "queued" || j.state === "running";
      return `
        <div class="job-row" data-job-id="${escapeHtml(j.job_id)}" tabindex="0" role="button">
          <div style="min-width:0">
            <div class="nav-item-title truncate">${escapeHtml(j.job_type)}</div>
            <div class="caption text-variant truncate">${escapeHtml(j.error_message || `${j.job_id.slice(0, 10)} · ${j.current_stage}`)}</div>
          </div>
          <div style="display:flex;align-items:center;gap:6px">
            <span class="badge ${stateBadgeClass(j.state)}">${escapeHtml(j.state)}</span>
            ${canCancel ? `<button class="btn btn-ghost btn-sm cancel-job-btn" data-cancel-id="${escapeHtml(j.job_id)}" type="button">Stop</button>` : ""}
          </div>
        </div>
      `;
    })
    .join("");

  box.querySelectorAll(".job-row").forEach((el) => {
    const open = async (e) => {
      if (e.target.closest(".cancel-job-btn")) return;
      await openJobEvents(el.dataset.jobId);
    };
    el.addEventListener("click", open);
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open(e);
      }
    });
  });

  box.querySelectorAll(".cancel-job-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await apiFetch(`/api/v1/jobs/${btn.dataset.cancelId}:cancel`, { method: "POST" });
        toast("Job cancellation requested.", "ok");
        await loadJobs();
      } catch (err) {
        toast(err.message, "err");
      }
    });
  });
}

async function openJobEvents(jobId) {
  const [job, data] = await Promise.all([
    apiFetch(`/api/v1/jobs/${jobId}`),
    apiFetch(`/api/v1/jobs/${jobId}/events`),
  ]);
  $("jobEventsTitle").textContent = `Job ${jobId.slice(0, 12)} Events`;
  $("jobEventsBox").classList.remove("hidden");
  if (job.error_message) {
    $("jobEventsError").textContent = job.error_message;
    $("jobEventsError").classList.remove("hidden");
  } else {
    $("jobEventsError").classList.add("hidden");
  }
  const list = data.events || [];
  $("jobEventsList").innerHTML = list.length
    ? list
        .map(
          (ev) => `
          <div>
            <strong class="data-md">#${ev.sequence}</strong>
            <span class="mono-inline">[${escapeHtml(ev.stage)}:${escapeHtml(ev.state)}]</span>
            <span>${escapeHtml(ev.summary)}</span>
          </div>`
        )
        .join("")
    : `<div class="caption text-variant">No stage events yet.</div>`;
}

async function loadTasks() {
  const query = state.selectedProjectId ? `?project_id=${encodeURIComponent(state.selectedProjectId)}` : "";
  const data = await apiFetch(`/api/v1/tasks${query}`);
  state.tasks = data.tasks || [];
  $("tasksCountBadge").textContent = String(state.tasks.length);
  const taskFp = JSON.stringify({ sel: state.selectedTask?.task_id, f: $("taskStateFilter").value, list: state.tasks });
  if (taskFp !== state.fpTasks) {
    state.fpTasks = taskFp;
    renderTasks();
    populateEvalTaskSelect();
  }
  if (state.selectedTask) {
    const stillHere = state.tasks.find((t) => t.task_id === state.selectedTask.task_id);
    if (stillHere && stillHere.lifecycle_state !== state.selectedTask.lifecycle_state) {
      await selectTask(stillHere.task_id, stillHere.version || 1);
    }
  }
}

function renderTasks() {
  const filter = $("taskStateFilter").value;
  const filtered = filter === "all" ? state.tasks : state.tasks.filter((t) => t.lifecycle_state === filter);
  const box = $("tasksList");
  if (!filtered.length) {
    box.innerHTML = `<div class="empty-inline">No tasks match the current filter.</div>`;
    return;
  }
  box.innerHTML = filtered
    .map((t) => {
      const active = state.selectedTask?.task_id === t.task_id ? "active" : "";
      return `
        <div class="task-card ${active}" data-task-id="${escapeHtml(t.task_id)}" data-version="${t.version || 1}" tabindex="0" role="button">
          <div class="badge-row">
            <span class="badge ${stateBadgeClass(t.lifecycle_state)}">${escapeHtml(t.lifecycle_state)}</span>
            <span class="badge badge-brand data-md">v${t.version || 1}</span>
          </div>
          <div class="label-md">${escapeHtml(t.title)}</div>
          <div class="caption text-variant">${escapeHtml(t.archetype || "")} · ${escapeHtml(t.target_file || "")}</div>
        </div>
      `;
    })
    .join("");

  box.querySelectorAll(".task-card").forEach((el) => {
    const open = () => selectTask(el.dataset.taskId, Number(el.dataset.version));
    el.addEventListener("click", open);
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open();
      }
    });
  });
}

async function selectTask(taskId, version) {
  try {
    const view = await apiFetch(`/api/v1/tasks/${taskId}/versions/${version}`);
    state.selectedTask = view;
    renderTasks();
    renderTaskDetail(view);
  } catch (err) {
    toast(err.message, "err");
  }
}

function renderUnifiedDiff(diffText) {
  if (!diffText) return "";
  return diffText
    .split("\n")
    .map((line) => {
      const safe = escapeHtml(line);
      if (line.startsWith("+") && !line.startsWith("+++")) return `<span class="diff-line-add">${safe}</span>`;
      if (line.startsWith("-") && !line.startsWith("---")) return `<span class="diff-line-del">${safe}</span>`;
      if (line.startsWith("@@") || line.startsWith("diff --git")) return `<span class="diff-line-hunk">${safe}</span>`;
      return safe;
    })
    .join("\n");
}

function setMatrixStep(elId, stepObj, invertLabel = false) {
  const el = $(elId);
  el.classList.remove("pass", "fail");
  if (!stepObj) {
    el.querySelector(".stat-value-sm").textContent = "Pending";
    return;
  }
  const ok = Boolean(stepObj.passed);
  const dur = stepObj.execution_time_sec ?? stepObj.duration_sec ?? 0;
  el.classList.add(ok ? "pass" : "fail");
  const text = invertLabel ? (ok ? "Fail-Verified" : "Trivial (Bad)") : ok ? "Passed" : "Failed";
  el.querySelector(".stat-value-sm").textContent = `${text} (${Number(dur).toFixed(2)}s)`;
}

function renderTaskDetail(v) {
  $("taskDetailEmpty").classList.add("hidden");
  $("taskDetailContent").classList.remove("hidden");

  $("dtLifecycle").textContent = v.lifecycle_state;
  $("dtLifecycle").className = `badge ${stateBadgeClass(v.lifecycle_state)}`;
  $("dtArchetype").textContent = v.archetype;
  $("dtVersion").textContent = `v${v.version}`;
  $("dtTitle").textContent = v.title;
  $("dtMeta").textContent = `${v.task_id} · ${v.target_file} :: ${v.target_symbol} · base ${String(v.base_commit || "").slice(0, 10)}`;

  const report = v.validation?.report;
  $("dtMatrixCategory").textContent = v.validation
    ? `${v.validation.status.toUpperCase()} · ${v.validation.failure_category}`
    : "NOT VALIDATED";
  $("dtMatrixVerdict").textContent = report?.verdict_summary || "";
  setMatrixStep("stepPre", report?.pre_check);
  setMatrixStep("stepPost", report?.post_check);
  setMatrixStep("stepRevert", report?.revert_check, true);

  $("dtInstruction").textContent = v.instruction_md || "";
  $("dtCriteria").innerHTML = (v.acceptance_criteria || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("");

  if (v.reference_patch_diff === null) {
    $("dtAclNotice").classList.remove("hidden");
    $("dtDiff").innerHTML = `<span class="text-variant">[REDACTED BY ACL POLICY]</span>`;
  } else {
    $("dtAclNotice").classList.add("hidden");
    $("dtDiff").innerHTML = renderUnifiedDiff(v.reference_patch_diff);
  }

  $("dtTests").textContent = v.test_code || "";

  const p = v.provenance || {};
  $("dtProvenance").innerHTML = `
    <div class="prov-cell"><span class="meta-k">Generator</span><span class="data-md">${escapeHtml(p.generator_name)} v${escapeHtml(p.generator_version)}</span></div>
    <div class="prov-cell"><span class="meta-k">Prompt Version</span><span class="data-md">${escapeHtml(p.prompt_version)}</span></div>
    <div class="prov-cell"><span class="meta-k">Input Digest</span><span class="mono-inline">${escapeHtml(String(p.input_digest || "").slice(0, 18))}</span></div>
    <div class="prov-cell"><span class="meta-k">Tree Digest</span><span class="mono-inline">${escapeHtml(String(v.tree_digest || "").slice(0, 18))}</span></div>
  `;

  const revs = v.reviews || [];
  $("dtReviewsHistory").innerHTML = revs.length
    ? revs
        .map(
          (r) => `
          <div class="review-row">
            <div>
              <span class="badge ${r.decision === "approve" ? "badge-success" : "badge-error"}">${escapeHtml(r.decision)}</span>
              <span style="margin-left:8px">${escapeHtml(r.reason)}</span>
            </div>
            <span class="caption text-variant">${escapeHtml(r.reviewer_id)}</span>
          </div>`
        )
        .join("")
    : `<div class="empty-inline">No review decisions recorded for this version.</div>`;

  const canReview = state.role === "admin" || state.role === "reviewer";
  const canEditOrExport = state.role !== "eval_worker";
  $("approveBtn").disabled = !canReview;
  $("rejectBtn").disabled = !canReview;
  $("editVersionBtn").disabled = !canEditOrExport;
  $("exportBundleBtn").disabled = !canEditOrExport;
}

function populateEvalTaskSelect() {
  const sel = $("evalTaskVersionSelect");
  if (!state.tasks.length) {
    sel.innerHTML = `<option value="">No task versions available</option>`;
    return;
  }
  sel.innerHTML = state.tasks
    .map((t) => `<option value="${escapeHtml(t.current_version_id)}">${escapeHtml(t.title)} (v${t.version || 1} · ${escapeHtml(t.lifecycle_state)})</option>`)
    .join("");
}

async function loadEvaluations() {
  const data = await apiFetch("/api/v1/evaluations");
  state.evaluations = data.evaluations || [];
  $("evalsCountBadge").textContent = String(state.evaluations.length);
  const tbody = $("evalsTableBody");
  if (!state.evaluations.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty-cell">No evaluation runs recorded yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.evaluations
    .map((e) => {
      const status = e.result || e.state;
      const score = e.score ? Number(e.score.score).toFixed(2) : "--";
      return `
        <tr data-eval-id="${escapeHtml(e.evaluation_id)}" tabindex="0">
          <td><strong>${escapeHtml(e.agent_name)}</strong> <span class="caption text-variant">v${escapeHtml(e.agent_version)}</span></td>
          <td class="mono-inline">${escapeHtml(e.task_version_id)}</td>
          <td><span class="badge ${stateBadgeClass(status)}">${escapeHtml(status)}</span></td>
          <td class="num data-md">${escapeHtml(score)}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("tr[data-eval-id]").forEach((row) => {
    const show = async () => {
      const detail = await apiFetch(`/api/v1/evaluations/${row.dataset.evalId}`);
      $("evalEvidenceTitle").textContent = `Evaluation ${detail.evaluation_id}`;
      $("evalEvidenceBody").textContent = JSON.stringify(detail.evidence || detail, null, 2);
      $("evalEvidenceBox").classList.remove("hidden");
    };
    row.addEventListener("click", show);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        show();
      }
    });
  });
}

async function loadTelemetry() {
  const [m, a] = await Promise.all([apiFetch("/api/v1/metrics"), apiFetch("/api/v1/audit-events")]);
  const counters = Object.entries(m.counters || {});
  const timers = Object.entries(m.timings || {});
  const tiles = [
    ...counters.map(([k, v]) => ({ k, v })),
    ...timers.map(([k, v]) => ({ k: `${k} (avg)`, v: `${Number(v.avg_sec || 0).toFixed(2)}s` })),
  ];
  $("metricsGrid").innerHTML = tiles.length
    ? tiles
        .map(
          (t) => `
          <div class="stat-card">
            <span class="stat-label">${escapeHtml(t.k)}</span>
            <span class="data-display">${escapeHtml(t.v)}</span>
          </div>`
        )
        .join("")
    : `<div class="empty-inline">No metrics recorded yet.</div>`;

  const events = a.audit_events || [];
  $("auditTableBody").innerHTML = events.length
    ? events
        .map(
          (ev) => `
          <tr>
            <td><strong>${escapeHtml(ev.action)}</strong></td>
            <td class="mono-inline">${escapeHtml(ev.target_type)}:${escapeHtml(ev.target_id)}</td>
            <td>${escapeHtml(ev.actor_id)}</td>
            <td class="num data-md">${escapeHtml(ev.created_at.replace("T", " ").slice(0, 19))}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="empty-cell">Audit log empty.</td></tr>`;
}

function wireEvents() {
  window.addEventListener("scroll", () => {
    $("topbar").classList.toggle("scrolled", window.scrollY > 4);
  });

  $("themeToggleBtn").addEventListener("click", () => {
    const isDarkNow =
      state.theme === "dark" ||
      (state.theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    applyTheme(isDarkNow ? "light" : "dark");
  });

  // Mobile sidebar drawer
  const closeDrawer = () => {
    $("sidebar").classList.remove("open");
    $("sidebarScrim").classList.add("hidden");
    $("mobileMenuBtn").setAttribute("aria-expanded", "false");
  };
  $("mobileMenuBtn").addEventListener("click", () => {
    const open = !$("sidebar").classList.contains("open");
    $("sidebar").classList.toggle("open", open);
    $("sidebarScrim").classList.toggle("hidden", !open);
    $("mobileMenuBtn").setAttribute("aria-expanded", String(open));
  });
  $("sidebarScrim").addEventListener("click", closeDrawer);

  // Main tabs + keyboard arrow navigation
  const mainTabs = Array.from(document.querySelectorAll(".tabs-bar .tab"));
  mainTabs.forEach((btn, idx) => {
    btn.addEventListener("click", async () => {
      mainTabs.forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      document.querySelectorAll(".tab-view").forEach((v) => v.classList.remove("active"));
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      $(`tab-${btn.dataset.tab}`).classList.add("active");
      if (btn.dataset.tab === "evaluations") await loadEvaluations();
      if (btn.dataset.tab === "telemetry") await loadTelemetry();
    });
    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") mainTabs[(idx + 1) % mainTabs.length].focus();
      if (e.key === "ArrowLeft") mainTabs[(idx - 1 + mainTabs.length) % mainTabs.length].focus();
    });
  });

  // Inner code/spec tabs
  document.querySelectorAll(".inner-tabs .tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".inner-tabs .tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".inner-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`inner-${btn.dataset.inner}`).classList.add("active");
    });
  });

  // Modals close + Escape focus restore
  document.querySelectorAll(".close-modal").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.close));
  });
  document.querySelectorAll("dialog.modal").forEach((dlg) => {
    dlg.addEventListener("close", () => {
      if (state.lastModalTrigger && typeof state.lastModalTrigger.focus === "function") {
        state.lastModalTrigger.focus();
        state.lastModalTrigger = null;
      }
    });
  });

  $("roleSelect").value = state.role;
  $("roleSelect").addEventListener("change", async (e) => {
    state.role = e.target.value;
    sessionStorage.setItem("autoswe_role", state.role);
    toast(`Active role switched to ${state.role}.`, "info");
    await refreshAll();
  });

  $("openAuthBtn").addEventListener("click", (e) => {
    $("bearerTokenInput").value = state.bearerToken;
    openModal("authModal", e.currentTarget);
  });
  $("authForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    state.bearerToken = $("bearerTokenInput").value.trim();
    sessionStorage.setItem("autoswe_token", state.bearerToken);
    updateAuthUI();
    closeModal("authModal");
    toast("Authentication settings updated.", "ok");
    await refreshAll();
  });
  $("clearAuthBtn").addEventListener("click", async () => {
    state.bearerToken = "";
    sessionStorage.removeItem("autoswe_token");
    $("bearerTokenInput").value = "";
    updateAuthUI();
    closeModal("authModal");
    await refreshAll();
  });

  $("openEngineBtn").addEventListener("click", (e) => {
    $("llmProviderSelect").value = state.llmProvider;
    $("llmModelInput").value = state.llmModel;
    $("llmApiKeyInput").value = state.llmApiKey;
    openModal("engineModal", e.currentTarget);
  });
  $("llmProviderSelect").addEventListener("change", (e) => {
    const defaults = {
      deterministic: "deterministic-ast",
      gemini: "gemini-2.5-flash",
      openai: "gpt-4o-mini",
      anthropic: "claude-3-5-sonnet-latest",
    };
    $("llmModelInput").value = defaults[e.target.value] || "gemini-2.5-flash";
  });
  $("engineForm").addEventListener("submit", (e) => {
    e.preventDefault();
    state.llmProvider = $("llmProviderSelect").value;
    state.llmModel = $("llmModelInput").value.trim() || "gemini-2.5-flash";
    state.llmApiKey = $("llmApiKeyInput").value.trim();
    sessionStorage.setItem("autoswe_llm_provider", state.llmProvider);
    sessionStorage.setItem("autoswe_llm_model", state.llmModel);
    sessionStorage.setItem("autoswe_llm_key", state.llmApiKey);
    if (state.llmProvider !== "deterministic") $("genMode").value = "llm";
    updateEngineUI();
    closeModal("engineModal");
    toast(`Synthesis engine set to ${state.llmProvider}.`, "ok");
  });
  $("clearEngineBtn").addEventListener("click", () => {
    state.llmProvider = "deterministic";
    state.llmModel = "gemini-2.5-flash";
    state.llmApiKey = "";
    sessionStorage.removeItem("autoswe_llm_key");
    sessionStorage.setItem("autoswe_llm_provider", "deterministic");
    updateEngineUI();
    closeModal("engineModal");
  });

  $("openIngestBtn").addEventListener("click", (e) => openModal("ingestModal", e.currentTarget));
  $("projLocator").addEventListener("input", (e) => {
    const val = e.target.value.trim().toLowerCase();
    if (val.startsWith("https://") || val.startsWith("git@")) {
      $("projSourceType").value = "git";
    } else if (val.endsWith(".zip")) {
      $("projSourceType").value = "zip";
    }
  });
  $("fillDemoRepoBtn").addEventListener("click", () => {
    $("projName").value = "mini-ecommerce";
    $("projSourceType").value = "local";
    $("projLocator").value = state.runtimeConfig?.default_repo || "./target_repos/mini_ecommerce";
  });
  $("ingestForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("submitIngestBtn");
    setLoading(btn, true, "Creating...");
    try {
      const created = await apiFetch("/api/v1/projects", {
        method: "POST",
        body: JSON.stringify({
          name: $("projName").value.trim(),
          source: {
            type: $("projSourceType").value,
            locator: $("projLocator").value.trim(),
          },
          retention_days: Number($("projRetention").value || 30),
        }),
      });
      state.selectedProjectId = created.project_id;
      closeModal("ingestModal");
      toast(`Ingested project '${created.name}'.`, "ok");
      await loadProjects();
      await loadTasks();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      setLoading(btn, false);
    }
  });

  $("resolveRevBtn").addEventListener("click", async () => {
    if (!state.selectedProjectId) return;
    const btn = $("resolveRevBtn");
    setLoading(btn, true, "Pinning...");
    try {
      await apiFetch(`/api/v1/projects/${state.selectedProjectId}/revisions:resolve`, { method: "POST", body: JSON.stringify({}) });
      toast("Revision pin job enqueued.", "ok");
      await loadJobs();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      setLoading(btn, false);
    }
  });

  $("detectEnvBtn").addEventListener("click", async () => {
    if (!state.selectedProjectId) return;
    const btn = $("detectEnvBtn");
    setLoading(btn, true, "Detecting...");
    try {
      await apiFetch(`/api/v1/projects/${state.selectedProjectId}/environment:detect`, { method: "POST", body: JSON.stringify({ confirm: true }) });
      toast("Environment detection job enqueued.", "ok");
      await loadJobs();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      setLoading(btn, false);
    }
  });

  $("generateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedProjectId) return;
    const btn = $("generateBtn");
    setLoading(btn, true, "Queueing...");
    const mode = $("genMode").value;
    const extraHeaders = {};
    if (mode === "llm") {
      if (state.llmProvider !== "deterministic") extraHeaders["X-LLM-Provider"] = state.llmProvider;
      if (state.llmApiKey) extraHeaders["X-LLM-API-Key"] = state.llmApiKey;
    }
    try {
      await apiFetch(`/api/v1/projects/${state.selectedProjectId}/tasks:generate`, {
        method: "POST",
        headers: extraHeaders,
        body: JSON.stringify({
          count: Number($("genCount").value),
          archetype: $("genArchetype").value || null,
          generation_mode: mode,
          provider: mode === "llm" ? state.llmProvider : "deterministic",
          model: state.llmModel,
        }),
      });
      toast("Task synthesis & 3-step matrix job started.", "ok");
      await loadJobs();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      setLoading(btn, false);
    }
  });

  $("refreshJobsBtn").addEventListener("click", loadJobs);
  $("closeJobEventsBtn").addEventListener("click", () => $("jobEventsBox").classList.add("hidden"));
  $("taskStateFilter").addEventListener("change", renderTasks);

  $("revalidateBtn").addEventListener("click", async () => {
    if (!state.selectedTask) return;
    try {
      await apiFetch(`/api/v1/task-versions/${state.selectedTask.task_version_id}:validate`, { method: "POST" });
      toast("Re-validation job queued.", "ok");
      await loadJobs();
    } catch (err) {
      toast(err.message, "err");
    }
  });

  $("editVersionBtn").addEventListener("click", (e) => {
    if (!state.selectedTask) return;
    $("editInstruction").value = state.selectedTask.instruction_md || "";
    $("editTests").value = state.selectedTask.test_code || "";
    $("editPatchDiff").value = state.selectedTask.reference_patch_diff || "";
    openModal("editVersionModal", e.currentTarget);
  });

  $("editVersionForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedTask) return;
    try {
      const created = await apiFetch(`/api/v1/tasks/${state.selectedTask.task_id}/versions`, {
        method: "POST",
        body: JSON.stringify({
          instruction_md: $("editInstruction").value,
          test_code: $("editTests").value,
          patch_diff: $("editPatchDiff").value,
        }),
      });
      closeModal("editVersionModal");
      toast(`Created immutable v${created.version}.`, "ok");
      await loadTasks();
      await selectTask(state.selectedTask.task_id, created.version);
    } catch (err) {
      toast(err.message, "err");
    }
  });

  async function submitReview(decision) {
    if (!state.selectedTask) return;
    const reason = $("reviewReason").value.trim();
    if (reason.length < 3) {
      toast("Please enter a review justification (min 3 chars).", "err");
      $("reviewReason").focus();
      return;
    }
    try {
      await apiFetch(`/api/v1/task-versions/${state.selectedTask.task_version_id}:review`, {
        method: "POST",
        body: JSON.stringify({ decision, reason }),
      });
      $("reviewReason").value = "";
      toast(`Task version ${decision}d.`, "ok");
      await loadTasks();
    } catch (err) {
      toast(err.message, "err");
    }
  }
  $("approveBtn").addEventListener("click", () => submitReview("approve"));
  $("rejectBtn").addEventListener("click", () => submitReview("reject"));

  $("exportBundleBtn").addEventListener("click", async () => {
    if (!state.selectedTask) return;
    try {
      const bundle = await apiFetch(`/api/v1/task-versions/${state.selectedTask.task_version_id}:export`, {
        method: "POST",
        body: JSON.stringify({ include_solution: $("exportIncludeSolution").checked }),
      });
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${bundle.instance_id || "autoswe_bundle"}.json`;
      a.click();
      URL.revokeObjectURL(url);
      toast(`Exported ${bundle.instance_id}.`, "ok");
    } catch (err) {
      toast(err.message, "err");
    }
  });

  $("evalSubmitForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const tvId = $("evalTaskVersionSelect").value;
    if (!tvId) {
      toast("Select a task version first.", "err");
      return;
    }
    const btn = $("submitEvalBtn");
    setLoading(btn, true, "Evaluating...");
    try {
      await apiFetch("/api/v1/evaluations", {
        method: "POST",
        body: JSON.stringify({
          task_version_id: tvId,
          agent: {
            type: "external",
            name: $("evalAgentName").value.trim(),
            version: $("evalAgentVersion").value.trim(),
          },
          candidate_patch_diff: $("evalCandidateDiff").value,
          scoring_policy: "tests_v1",
        }),
      });
      toast("Isolated evaluation queued.", "ok");
      await loadJobs();
      await loadEvaluations();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      setLoading(btn, false);
    }
  });
  $("refreshEvalsBtn").addEventListener("click", loadEvaluations);
  $("closeEvalEvidenceBtn").addEventListener("click", () => $("evalEvidenceBox").classList.add("hidden"));

  $("refreshTelemetryBtn").addEventListener("click", loadTelemetry);
  $("runJanitorBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/v1/admin/janitor", { method: "POST" });
      toast(`Janitor cleaned ${res.deleted_records} records, ${res.deleted_blobs} blobs.`, "ok");
      await loadTelemetry();
    } catch (err) {
      toast(err.message, "err");
    }
  });
}

async function refreshAll() {
  try {
    await Promise.all([loadProjects(), loadJobs(), loadTasks(), loadEvaluations()]);
  } catch (err) {
    toast(err.message, "err");
  }
}

window.addEventListener("DOMContentLoaded", async () => {
  applyTheme(state.theme);
  wireEvents();
  updateEngineUI();
  updateAuthUI();
  await checkHealth();
  await refreshAll();
});
