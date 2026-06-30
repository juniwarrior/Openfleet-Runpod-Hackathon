const chatDialog = document.querySelector("[data-chat-dialog]");
const employeeDialog = document.querySelector("[data-employee-dialog]");
const observabilityDialog = document.querySelector("[data-observability-dialog]");
const sourceDialog = document.querySelector("[data-source-dialog]");
const datasetDialog = document.querySelector("[data-dataset-dialog]");
const gatewayState = JSON.parse(document.querySelector("#gateway-state")?.textContent || "{}");

document.querySelector("[data-open-chat]")?.addEventListener("click", () => chatDialog.showModal());
document.querySelector("[data-show-employee-form]")?.addEventListener("click", () => employeeDialog.showModal());
document.querySelector("[data-close-observability]")?.addEventListener("click", () => observabilityDialog.close());
document.querySelector("[data-close-source]")?.addEventListener("click", () => sourceDialog.close());
document.querySelector("[data-close-dataset]")?.addEventListener("click", () => datasetDialog.close());

const collapsibleSections = [...document.querySelectorAll(".collapsible")];

function setSectionCollapsed(section, collapsed) {
  section.classList.toggle("collapsed", collapsed);
  section.querySelector("[data-collapse-toggle]")?.replaceChildren(document.createTextNode(collapsed ? "Expand" : "Collapse"));
}

function expandSection(section, collapseOthers = false) {
  if (!section) return;
  if (collapseOthers) {
    collapsibleSections.forEach((item) => {
      if (item !== section) setSectionCollapsed(item, true);
    });
  }
  setSectionCollapsed(section, false);
  section.scrollIntoView({ behavior: "smooth", block: "start" });
}

collapsibleSections.forEach((section) => {
  const head = section.querySelector(".section-head");
  if (!head) return;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "collapse-toggle";
  button.dataset.collapseToggle = "";
  button.textContent = section.classList.contains("collapsed") ? "Expand" : "Collapse";
  button.addEventListener("click", () => {
    setSectionCollapsed(section, !section.classList.contains("collapsed"));
  });
  head.append(button);
});

document.querySelectorAll(".sidebar nav a[href^='#']").forEach((link) => {
  link.addEventListener("click", (event) => {
    const target = document.querySelector(link.getAttribute("href"));
    if (!target) return;
    event.preventDefault();
    if (target.classList.contains("collapsible")) {
      expandSection(target, true);
      return;
    }
    collapsibleSections.forEach((section) => setSectionCollapsed(section, true));
    target.scrollIntoView({ behavior: "smooth", block: "start" });
  });
});

document.querySelector("[data-probe-runpod]")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.textContent = "Checking...";
  const response = await fetch("/api/runpod/probe", { method: "POST" });
  const result = await response.json();
  button.textContent = result.runpod_key_present ? "RunPod Ready" : "Demo Mode";
  alert(JSON.stringify(result, null, 2));
});

document.querySelector("[data-send-chat]")?.addEventListener("click", async () => {
  const output = document.querySelector("[data-chat-output]");
  output.textContent = "Sending...";
  const response = await fetch("/v1/chat/completions", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${document.querySelector("[data-chat-key]").value}`,
    },
    body: JSON.stringify({
      model: document.querySelector("[data-chat-model]").value,
      messages: [{ role: "user", content: document.querySelector("[data-chat-prompt]").value }],
      max_tokens: 160,
      data_sources: [document.querySelector("[data-chat-source]").value],
    }),
  });
  output.textContent = JSON.stringify(await response.json(), null, 2);
});

document.querySelector("[data-employee-form]")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  await fetch("/api/employees", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: form.get("name"),
      email: form.get("email"),
      department: form.get("department"),
      monthly_budget_usd: Number(form.get("monthly_budget_usd")),
      monthly_token_limit: Number(form.get("monthly_token_limit")),
      model_ids: form.getAll("model_ids"),
      data_source_ids: form.getAll("data_source_ids"),
      tool_ids: form.getAll("tool_ids"),
    }),
  });
  location.reload();
});

document.querySelector("[data-finetune-form]")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  await fetch("/api/fine-tunes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: form.get("name"),
      owner_employee_id: Number(form.get("owner_employee_id")),
      base_model_id: form.get("base_model_id"),
      dataset_ids: form.getAll("dataset_ids"),
      budget_usd: Number(form.get("budget_usd")),
      optimization_method: form.get("optimization_method"),
      approval_note: "Owner-approved governed fine-tune.",
    }),
  });
  location.reload();
});

document.querySelectorAll("[data-complete-finetune]").forEach((button) => {
  button.addEventListener("click", async () => {
    button.textContent = "Finishing...";
    await fetch(`/api/fine-tunes/${button.dataset.jobId}/complete`, { method: "POST" });
    location.reload();
  });
});

document.querySelector("[data-ft-data-upload-form]")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  await fetch("/api/fine-tuning-data/files", {
    method: "POST",
    body: data,
  });
  location.reload();
});

document.querySelector("[data-ft-dataset-form]")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  await fetch("/api/fine-tuning-data/datasets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: form.get("name"),
      builder_model: form.get("builder_model"),
      file_ids: form.getAll("file_ids").map(Number),
      data_source_ids: form.getAll("data_source_ids"),
      employee_ids: form.getAll("employee_ids").map(Number),
      max_examples: Number(form.get("max_examples") || 20),
    }),
  });
  location.reload();
});

function policyPayload(form) {
  return {
    employee_id: Number(form.get("employee_id")),
    model_ids: form.getAll("model_ids"),
    data_source_ids: form.getAll("data_source_ids"),
    tool_ids: form.getAll("tool_ids"),
    monthly_budget_usd: Number(form.get("monthly_budget_usd")),
    monthly_token_limit: Number(form.get("monthly_token_limit")),
    active: form.get("active") === "on",
  };
}

document.querySelector("[data-employee-policy-form]")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  await fetch("/api/policies", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(policyPayload(form)),
  });
  location.reload();
});

function formatUsd(value) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 4 }).format(Number(value || 0));
}

function pct(used, limit) {
  if (!limit) return 0;
  return Math.min(100, Math.max(0, (Number(used) / Number(limit)) * 100));
}

function setChips(container, values) {
  container.replaceChildren();
  if (!values.length) {
    const empty = document.createElement("span");
    empty.textContent = "None";
    container.append(empty);
    return;
  }
  values.forEach((value) => {
    const chip = document.createElement("span");
    chip.textContent = value;
    container.append(chip);
  });
}

function renderUsageChart(container, buckets) {
  container.replaceChildren();
  const maxTokens = Math.max(1, ...buckets.map((bucket) => bucket.tokens));
  buckets.forEach((bucket) => {
    const item = document.createElement("div");
    item.className = "usage-bar";

    const fill = document.createElement("span");
    fill.style.height = `${Math.max(4, (bucket.tokens / maxTokens) * 100)}%`;
    fill.className = bucket.blocked ? "has-blocked" : "";

    const label = document.createElement("small");
    label.textContent = bucket.hour;

    const tooltip = document.createElement("em");
    tooltip.textContent = `${bucket.requests} req · ${bucket.tokens} tokens · ${formatUsd(bucket.cost_usd)}${bucket.blocked ? ` · ${bucket.blocked} blocked` : ""}`;

    item.append(fill, label, tooltip);
    container.append(item);
  });
}

function renderActivity(container, logs) {
  container.replaceChildren();
  if (!logs.length) {
    const empty = document.createElement("p");
    empty.className = "body-copy";
    empty.textContent = "No activity yet.";
    container.append(empty);
    return;
  }
  logs.forEach((log) => {
    const row = document.createElement("div");
    const status = document.createElement("strong");
    status.className = log.decision === "blocked" ? "danger-text" : "ok-text";
    status.textContent = log.decision;

    const meta = document.createElement("span");
    meta.textContent = `${log.created_at} · ${log.action} · ${log.model_id || "system"}`;

    const usage = document.createElement("small");
    const tokens = Number(log.input_tokens || 0) + Number(log.output_tokens || 0);
    usage.textContent = `${tokens} tokens · ${formatUsd(log.cost_usd)}`;

    const detail = document.createElement("p");
    detail.textContent = log.detail;

    row.append(status, meta, usage, detail);
    if (log.prompt_text || log.response_text) {
      const transcript = document.createElement("div");
      transcript.className = "qa-transcript";

      const prompt = document.createElement("section");
      const promptLabel = document.createElement("b");
      promptLabel.textContent = "Asked";
      const promptText = document.createElement("p");
      promptText.textContent = log.prompt_text || "No prompt captured.";
      prompt.append(promptLabel, promptText);

      const answer = document.createElement("section");
      const answerLabel = document.createElement("b");
      answerLabel.textContent = "Model response";
      const answerText = document.createElement("p");
      answerText.textContent = log.response_text || "No model response captured.";
      answer.append(answerLabel, answerText);

      transcript.append(prompt, answer);
      row.append(transcript);
    }
    container.append(row);
  });
}

function renderBrightRuns(container, runs) {
  container.replaceChildren();
  if (!runs.length) {
    const empty = document.createElement("p");
    empty.className = "body-copy";
    empty.textContent = "No Bright Data runs yet.";
    container.append(empty);
    return;
  }
  runs.forEach((run) => {
    const row = document.createElement("div");
    const status = document.createElement("strong");
    status.className = run.status === "ok" ? "ok-text" : "danger-text";
    status.textContent = `${run.status} · ${run.mode}`;

    const meta = document.createElement("span");
    meta.textContent = `${run.created_at} · ${run.tool_id} · ${run.zone || "default zone"}`;

    const target = document.createElement("p");
    target.textContent = run.query || run.target;

    const preview = document.createElement("small");
    preview.textContent = run.error || run.response_preview || "No preview returned.";

    row.append(status, meta, target, preview);
    container.append(row);
  });
}

function openEmployeeObservability(employeeId) {
  const employee = gatewayState.employees?.find((item) => String(item.id) === String(employeeId));
  if (!employee) return;

  document.querySelector("[data-obs-name]").textContent = employee.name;
  document.querySelector("[data-obs-meta]").textContent = `${employee.department} · ${employee.role} · ${employee.active ? "active" : "inactive"}`;
  document.querySelector("[data-obs-budget]").textContent = `${formatUsd(employee.used_usd)} / ${formatUsd(employee.monthly_budget_usd)}`;
  document.querySelector("[data-obs-tokens]").textContent = `${employee.used_tokens} / ${employee.monthly_token_limit}`;
  document.querySelector("[data-obs-allowed]").textContent = employee.observability.allowed_count;
  document.querySelector("[data-obs-blocked]").textContent = employee.observability.blocked_count;

  document.querySelector("[data-policy-employee-id]").value = employee.id;
  document.querySelector("[data-policy-budget]").value = employee.monthly_budget_usd;
  document.querySelector("[data-policy-token-limit]").value = employee.monthly_token_limit;
  document.querySelector("[data-policy-active]").checked = Boolean(employee.active);
  document.querySelectorAll("[data-policy-model]").forEach((input) => {
    input.checked = employee.models.includes(input.value);
  });
  document.querySelectorAll("[data-policy-source]").forEach((input) => {
    input.checked = employee.data_sources.includes(input.value);
  });
  document.querySelectorAll("[data-policy-tool]").forEach((input) => {
    input.checked = employee.tools.includes(input.value);
  });

  renderUsageChart(document.querySelector("[data-obs-chart]"), employee.observability.activity_hours);
  setChips(document.querySelector("[data-obs-models]"), employee.models);
  setChips(document.querySelector("[data-obs-sources]"), employee.data_sources);
  setChips(document.querySelector("[data-obs-tools]"), employee.tools);
  renderBrightRuns(document.querySelector("[data-obs-bright-runs]"), employee.bright_data_runs || []);
  renderActivity(document.querySelector("[data-obs-activity]"), employee.recent_activity);

  observabilityDialog.showModal();
}

document.querySelectorAll("[data-employee-card]").forEach((card) => {
  card.addEventListener("click", () => openEmployeeObservability(card.dataset.employeeId));
  card.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openEmployeeObservability(card.dataset.employeeId);
    }
  });
});

function formatBytes(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function renderAssets(container, assets) {
  container.replaceChildren();
  if (!assets.length) {
    const empty = document.createElement("p");
    empty.className = "body-copy";
    empty.textContent = "No assets uploaded yet.";
    container.append(empty);
    return;
  }
  assets.forEach((asset) => {
    const row = document.createElement("div");
    const type = document.createElement("span");
    type.className = "asset-type";
    type.textContent = asset.asset_type;

    const body = document.createElement("section");
    const name = document.createElement("strong");
    name.textContent = asset.name;
    const meta = document.createElement("small");
    meta.textContent = `${asset.file_name} · ${formatBytes(asset.file_size)} · ${asset.created_at}`;
    body.append(name, meta);

    row.append(type, body);
    container.append(row);
  });
}

function openSourceDetail(sourceId) {
  const source = gatewayState.data_sources?.find((item) => item.id === sourceId);
  if (!source) return;
  document.querySelector("[data-source-name]").textContent = source.name;
  document.querySelector("[data-source-meta]").textContent = `${source.kind} · ${source.owner_department} · ${source.risk_level} · ${source.description}`;
  document.querySelector("[data-upload-source-id]").value = source.id;
  renderAssets(document.querySelector("[data-source-assets]"), source.assets || []);
  sourceDialog.showModal();
}

document.querySelectorAll("[data-source-card]").forEach((card) => {
  card.addEventListener("click", () => openSourceDetail(card.dataset.sourceId));
  card.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openSourceDetail(card.dataset.sourceId);
    }
  });
});

function openDatasetDetail(datasetId) {
  const dataset = gatewayState.fine_tune_datasets?.find((item) => item.id === datasetId);
  if (!dataset) return;
  document.querySelector("[data-dataset-name]").textContent = dataset.name;
  document.querySelector("[data-dataset-meta]").textContent = `${dataset.id} · ${dataset.builder_model} · ${dataset.example_count} examples · ${dataset.file_path}`;
  document.querySelector("[data-dataset-preview]").textContent = dataset.preview || "No preview available.";
  datasetDialog.showModal();
}

document.querySelectorAll("[data-dataset-card]").forEach((card) => {
  card.addEventListener("click", () => openDatasetDetail(card.dataset.datasetId));
  card.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openDatasetDetail(card.dataset.datasetId);
    }
  });
});

document.querySelector("[data-source-upload-form]")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const sourceId = data.get("data_source_id");
  await fetch(`/api/data-sources/${sourceId}/assets`, {
    method: "POST",
    body: data,
  });
  location.reload();
});
