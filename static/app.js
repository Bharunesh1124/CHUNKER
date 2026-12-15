const state = {
  docs: [],
  lastExtracted: null,
  history: [],
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// --- Time-aware Greeting ---
(function setGreeting() {
  const h = new Date().getHours();
  const label = h < 12 ? "Good morning!" : h < 17 ? "Good afternoon!" : "Good evening!";
  $("greeting-heading").textContent = label;
})();

// --- PDF Viewer Drawer ---
function openDocumentDrawer(docId, filename, pageNumber = 1) {
  const drawer = $("pdf-drawer");
  const title = $("pdf-drawer-title");
  const pageBadge = $("pdf-drawer-page");
  const extLink = $("pdf-drawer-external");
  const body = $("pdf-drawer-body");

  const baseUrl = `/api/documents/${encodeURIComponent(docId)}/file`;
  const isImage = /\.(png|jpe?g|webp|bmp|tiff)$/i.test(filename);
  const fullUrl = isImage ? baseUrl : `${baseUrl}#page=${pageNumber}`;

  title.textContent = filename;
  title.title = filename;
  pageBadge.textContent = isImage ? "Image" : `Page ${pageNumber}`;
  extLink.href = fullUrl;

  if (isImage) {
    body.innerHTML = `<img src="${baseUrl}" alt="${escapeHtml(filename)}" class="max-w-full max-h-full object-contain p-4" />`;
  } else {
    body.innerHTML = `<iframe src="${fullUrl}" class="w-full h-full border-0" title="${escapeHtml(filename)}"></iframe>`;
  }

  drawer.classList.remove("hidden");
  drawer.classList.add("flex");
}

$("pdf-drawer-close").addEventListener("click", () => {
  $("pdf-drawer").classList.add("hidden");
  $("pdf-drawer").classList.remove("flex");
  $("pdf-drawer-body").innerHTML = "";
});

// --- One-Click Executive Summary ---
function appendSummaryCard(result) {
  const container = $("chat-messages");
  const data = result.data || {};
  const wrap = document.createElement("div");
  wrap.className = "flex flex-col gap-3 max-w-3xl";

  const renderList = (items) =>
    (items || [])
      .map(
        (item) =>
          `<li class="flex items-start gap-2.5"><span class="w-1.5 h-1.5 rounded-full bg-primary mt-2 shrink-0"></span><span class="flex-1">${escapeHtml(item)}</span></li>`
      )
      .join("");

  const mdText = [
    `# ${data.main_topic || "Document Summary"}`,
    "",
    "## Key Concepts",
    ...(data.key_concepts || []).map((x) => `- ${x}`),
    "",
    "## Important Comparisons",
    ...(data.important_comparisons || []).map((x) => `- ${x}`),
    "",
    "## Takeaways",
    ...(data.takeaways || []).map((x) => `- ${x}`),
  ].join("\n");

  wrap.innerHTML = `
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-2">
        <span class="px-2 py-0.5 rounded bg-primary/15 border border-primary/30 text-primary font-label-sm text-label-sm">EXECUTIVE SUMMARY</span>
        <span class="font-label-sm text-label-sm text-on-surface-variant">${escapeHtml((result.filenames || []).join(", "))}</span>
      </div>
      <button type="button" class="copy-summary-btn inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface-container-lowest border border-outline-variant text-on-surface-variant hover:text-on-surface font-label-sm text-label-sm transition-colors">
        <span class="material-symbols-outlined text-[14px]">content_copy</span>
        <span>Copy</span>
      </button>
    </div>
    <div class="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col gap-4">
      <div>
        <span class="font-label-sm text-label-sm text-primary uppercase tracking-wider">Main Topic</span>
        <h3 class="font-headline-sm text-headline-sm text-on-surface mt-0.5">${escapeHtml(data.main_topic || "Summary")}</h3>
      </div>
      <div>
        <h4 class="font-title-md text-title-md text-on-surface mb-2">Key Concepts</h4>
        <ul class="flex flex-col gap-2 font-body-sm text-body-sm text-on-surface-variant">${renderList(data.key_concepts)}</ul>
      </div>
      ${
        (data.important_comparisons || []).length
          ? `<div>
              <h4 class="font-title-md text-title-md text-on-surface mb-2">Important Comparisons</h4>
              <ul class="flex flex-col gap-2 font-body-sm text-body-sm text-on-surface-variant">${renderList(data.important_comparisons)}</ul>
            </div>`
          : ""
      }
      <div>
        <h4 class="font-title-md text-title-md text-on-surface mb-2">Takeaways</h4>
        <ul class="flex flex-col gap-2 font-body-sm text-body-sm text-on-surface-variant">${renderList(data.takeaways)}</ul>
      </div>
    </div>
  `;

  wrap.querySelector(".copy-summary-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(mdText);
  });

  container.appendChild(wrap);
  container.scrollTop = container.scrollHeight;
}

async function runOneClickSummary() {
  switchView("rag");
  const selectedDocs = Array.from(document.querySelectorAll(".doc-filter:checked")).map(
    (cb) => cb.value
  );

  appendUserMessage("Generate one-click Executive Summary");
  addHistory("Executive Summary", "rag");
  $("robo-status-text").textContent = "Generating structured summary...";
  const thinking = appendAssistantMessage("Analyzing document structure and summarizing...");

  try {
    const res = await fetch("/api/summarize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        doc_ids: selectedDocs.length ? selectedDocs : null,
      }),
    });
    const result = await res.json();
    thinking.remove();
    if (!res.ok) throw new Error(result.detail || "Summarization failed");
    appendSummaryCard(result);
  } catch (err) {
    thinking.remove();
    appendAssistantMessage(`Error: ${err.message}`);
  } finally {
    $("robo-status-text").textContent =
      "Ask questions, extract structured tables, or scan your indexed PDFs — 100% offline.";
  }
}

// --- View / Tab Switching ---
function switchView(viewName) {
  if (viewName === "summarize") {
    runOneClickSummary();
    return;
  }

  ["rag", "extract", "vision"].forEach((v) => {
    const el = $(`view-${v}`);
    if (v === viewName) {
      el.classList.remove("hidden");
      el.classList.add("flex");
    } else {
      el.classList.add("hidden");
      el.classList.remove("flex");
    }
  });

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    const active = btn.dataset.view === viewName;
    btn.className = active
      ? "nav-tab flex items-center gap-3 py-2 text-primary border-l-2 border-primary pl-3 bg-surface-container-high rounded-r-lg font-title-md text-title-md transition-colors duration-150 text-left"
      : "nav-tab flex items-center gap-3 py-2 text-on-surface-variant pl-3 hover:bg-surface-container-high hover:text-on-surface rounded-lg font-title-md text-title-md transition-colors duration-150 text-left";
  });

  document.querySelectorAll(".focus-pill").forEach((pill) => {
    const active = pill.dataset.focus === viewName;
    pill.className = active
      ? "focus-pill px-3.5 py-1.5 rounded-full font-label-lg text-label-lg bg-primary text-on-primary font-semibold transition-colors duration-150"
      : "focus-pill px-3.5 py-1.5 rounded-full font-label-lg text-label-lg bg-surface-container-low border border-outline-variant text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface transition-colors duration-150";
  });
}

document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});
document.querySelectorAll(".focus-pill").forEach((pill) => {
  pill.addEventListener("click", () => switchView(pill.dataset.focus));
});

// --- History Sidebar ---
function addHistory(label, viewName) {
  state.history.unshift({ label, viewName });
  state.history = state.history.slice(0, 8);
  const list = $("recent-history-list");
  list.innerHTML = state.history
    .map(
      (item, idx) => `
      <li data-idx="${idx}" class="px-2.5 py-2 rounded-lg bg-surface-container-high border border-outline-variant text-on-surface font-body-sm text-body-sm truncate cursor-pointer hover:border-primary transition-colors">
        ${idx + 1}. ${escapeHtml(item.label)}
      </li>`
    )
    .join("");
  list.querySelectorAll("li").forEach((li) => {
    li.addEventListener("click", () => {
      const entry = state.history[Number(li.dataset.idx)];
      if (entry) switchView(entry.viewName);
    });
  });
}

$("clear-history-btn").addEventListener("click", () => {
  state.history = [];
  $("recent-history-list").innerHTML = `<li class="px-2.5 py-2 rounded-lg bg-surface-container-lowest border border-outline-variant text-on-surface-variant font-body-sm text-body-sm">Ask a question or extract JSON to see history here.</li>`;
});

// --- Health ---
async function refreshHealth() {
  try {
    await fetch("/api/health");
  } catch {
    // Silent background check
  }
}

// --- Documents & Upload ---
function renderDocuments(filterText = "") {
  const list = $("indexed-docs-list");
  const needle = filterText.trim().toLowerCase();
  const filtered = needle
    ? state.docs.filter((d) => d.filename.toLowerCase().includes(needle))
    : state.docs;

  if (!filtered.length) {
    list.innerHTML = `<p class="font-body-sm text-body-sm text-on-surface-variant text-center py-4">${needle ? "No matching documents." : "No documents indexed yet."}</p>`;
    return;
  }

  list.innerHTML = filtered
    .map(
      (doc) => `
    <div class="doc-item bg-surface-container-lowest border border-outline-variant rounded-lg p-2.5 flex flex-col gap-2 hover:bg-surface-container-high transition-colors">
      <div class="flex items-start gap-2.5">
        <input type="checkbox" class="doc-filter mt-0.5 rounded bg-surface-container-lowest border-outline-variant text-primary focus:ring-primary focus:ring-offset-0" value="${escapeHtml(doc.doc_id)}" />
        <div class="min-w-0 flex-1">
          <p class="font-label-lg text-label-lg text-on-surface truncate" title="${escapeHtml(doc.filename)}">${escapeHtml(doc.filename)}</p>
          <div class="flex items-center gap-2">
            <p class="font-label-sm text-label-sm text-on-surface-variant">${doc.page_count} page${doc.page_count === 1 ? "" : "s"} · ${doc.chunk_count} chunk${doc.chunk_count === 1 ? "" : "s"}</p>
            ${doc.used_ocr ? `<span class="px-1.5 py-0.5 rounded bg-primary/15 text-primary font-label-sm text-label-sm">OCR</span>` : ""}
          </div>
        </div>
      </div>
      <div class="flex items-center justify-end gap-3 pt-1 border-t border-outline-variant/60">
        <button type="button" data-open="${escapeHtml(doc.doc_id)}" data-filename="${escapeHtml(doc.filename)}" class="open-doc-btn font-label-sm text-label-sm text-primary hover:underline flex items-center gap-1">
          <span class="material-symbols-outlined text-[14px]">open_in_new</span>
          <span>Open</span>
        </button>
        <button type="button" data-del="${escapeHtml(doc.doc_id)}" class="delete-doc-btn font-label-sm text-label-sm text-error hover:underline flex items-center gap-1">
          <span class="material-symbols-outlined text-[14px]">delete</span>
          <span>Delete</span>
        </button>
      </div>
    </div>`
    )
    .join("");

  list.querySelectorAll(".open-doc-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      openDocumentDrawer(btn.dataset.open, btn.dataset.filename, 1);
    });
  });

  list.querySelectorAll("[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await fetch(`/api/documents/${encodeURIComponent(btn.dataset.del)}`, { method: "DELETE" });
      await loadDocuments();
    });
  });
}

async function loadDocuments() {
  const res = await fetch("/api/documents");
  const data = await res.json();
  state.docs = data.documents || [];

  const totalChunks = state.docs.reduce((sum, d) => sum + (d.chunk_count || 0), 0);
  $("doc-count-badge").textContent = `${state.docs.length} file${state.docs.length === 1 ? "" : "s"}`;
  $("footer-chunks-count").textContent = `${totalChunks} chunks`;
  $("right-chunks-summary").textContent = `${totalChunks} chunks indexed locally in ChromaDB.`;

  const targetDoc = $("target-doc");
  const prevVal = targetDoc.value;
  targetDoc.innerHTML = `<option value="">All Documents (RAG Search)</option>`;
  for (const doc of state.docs) {
    const opt = document.createElement("option");
    opt.value = doc.doc_id;
    opt.textContent = `${doc.filename} (${doc.page_count}p)`;
    targetDoc.appendChild(opt);
  }
  targetDoc.value = prevVal;

  renderDocuments($("doc-search").value);
}

$("doc-search").addEventListener("input", (e) => renderDocuments(e.target.value));
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("doc-search").focus();
  }
});

async function uploadFiles(files) {
  if (!files.length) return;
  const status = $("upload-status");
  status.textContent = `Parsing & indexing ${files.length} file(s)...`;

  const form = new FormData();
  for (const f of files) form.append("files", f);

  try {
    const res = await fetch("/api/ingest", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Upload failed");
    const summary = data.ingested
      .map((d) => `${d.filename} (${d.chunk_count} chunks${d.used_ocr ? ", OCR" : ""})`)
      .join(", ");
    status.textContent = `Indexed: ${summary}`;
    await loadDocuments();
  } catch (err) {
    status.textContent = `Error: ${err.message}`;
  }
}

const dropzone = $("upload-dropzone");
const fileInput = $("file-input");

dropzone.addEventListener("click", () => fileInput.click());
$("attach-btn").addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (e) => uploadFiles(e.target.files));

dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("border-primary", "bg-surface-container-high");
});
dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("border-primary", "bg-surface-container-high");
});
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("border-primary", "bg-surface-container-high");
  uploadFiles(e.dataTransfer.files);
});

// --- RAG Chat ---
function appendUserMessage(text) {
  const container = $("chat-messages");
  const wrap = document.createElement("div");
  wrap.className = "flex justify-end";
  wrap.innerHTML = `<div class="max-w-xl bg-surface-container-high border border-outline-variant rounded-xl px-4 py-3 text-on-surface font-body-md text-body-md whitespace-pre-wrap">${escapeHtml(text)}</div>`;
  container.appendChild(wrap);
  container.scrollTop = container.scrollHeight;
}

function formatAnswerHtml(text) {
  const lines = String(text).split(/\r?\n/);
  const listItems = [];
  const otherLines = [];

  for (const raw of lines) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const match = trimmed.match(/^(?:[-*•]|\d+\.)\s+(.*)$/);
    if (match) {
      let body = escapeHtml(match[1]);
      body = body.replace(/\*\*(.+?)\*\*/g, '<strong class="font-semibold text-on-surface">$1</strong>');
      listItems.push(
        `<li class="flex items-start gap-2.5"><span class="w-1.5 h-1.5 rounded-full bg-primary mt-2 shrink-0"></span><span class="flex-1">${body}</span></li>`
      );
    } else {
      let lineHtml = escapeHtml(trimmed);
      lineHtml = lineHtml.replace(/\*\*(.+?)\*\*/g, '<strong class="font-semibold text-on-surface">$1</strong>');
      otherLines.push(`<p>${lineHtml}</p>`);
    }
  }

  let html = otherLines.join("");
  if (listItems.length) {
    html += `<ul class="flex flex-col gap-2.5 mt-1">${listItems.join("")}</ul>`;
  }
  return html || `<p>${escapeHtml(text)}</p>`;
}

function appendAssistantMessage(text, sources = []) {
  const container = $("chat-messages");
  const wrap = document.createElement("div");
  wrap.className = "flex flex-col gap-3 max-w-3xl";

  const badgesHtml = sources
    .map(
      (s) => `
      <button type="button" data-doc-id="${escapeHtml(s.doc_id)}" data-filename="${escapeHtml(s.filename)}" data-page="${s.page_number}" class="citation-pill inline-flex items-center gap-1 px-2 py-0.5 rounded bg-surface-container-low border border-outline-variant text-primary font-label-sm text-label-sm hover:border-primary transition-colors">
        <span>${escapeHtml(s.filename)} · p.${s.page_number}</span>
      </button>`
    )
    .join("");

  wrap.innerHTML = `
    <div class="flex items-center gap-2">
      <span class="px-2 py-0.5 rounded bg-primary/15 border border-primary/30 text-primary font-label-sm text-label-sm">LOCAL RAG</span>
      <span class="font-label-sm text-label-sm text-on-surface-variant">${sources.length} citation${sources.length === 1 ? "" : "s"}</span>
    </div>
    <div class="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col gap-4">
      <div class="font-body-md text-body-md text-on-surface-variant leading-relaxed flex flex-col gap-2">${formatAnswerHtml(text)}</div>
      ${badgesHtml ? `<div class="flex flex-wrap gap-2 pt-2 border-t border-outline-variant/60">${badgesHtml}</div>` : ""}
    </div>
  `;

  wrap.querySelectorAll(".citation-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      openDocumentDrawer(
        btn.dataset.docId,
        btn.dataset.filename,
        Number(btn.dataset.page) || 1
      );
    });
  });

  container.appendChild(wrap);
  container.scrollTop = container.scrollHeight;
  return wrap;
}

$("clear-chat-btn").addEventListener("click", () => {
  const hero = $("robo-hero");
  $("chat-messages").innerHTML = "";
  if (hero) $("chat-messages").appendChild(hero);
  $("robo-status-text").textContent =
    "Ask questions, extract structured tables, or scan your indexed PDFs — 100% offline.";
});

$("prompt-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("prompt-input");
  const question = input.value.trim();
  if (!question) return;

  const selectedDocs = Array.from(document.querySelectorAll(".doc-filter:checked")).map(
    (cb) => cb.value
  );

  input.value = "";
  appendUserMessage(question);
  addHistory(question, "rag");
  $("robo-status-text").textContent = "Reading your sources and generating an answer...";
  const thinking = appendAssistantMessage("Searching documents and thinking...");

  try {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        doc_ids: selectedDocs.length ? selectedDocs : null,
      }),
    });
    const data = await res.json();
    thinking.remove();
    if (!res.ok) throw new Error(data.detail || "Request failed");
    appendAssistantMessage(data.answer, data.sources || []);
  } catch (err) {
    thinking.remove();
    appendAssistantMessage(`Error: ${err.message}`);
  } finally {
    $("robo-status-text").textContent =
      "Ask questions, extract structured tables, or scan your indexed PDFs — 100% offline.";
  }
});

// --- Structured Extractor ---
$("schema-mode").addEventListener("change", (e) => {
  $("custom-fields-wrap").classList.toggle("hidden", e.target.value !== "custom");
});

$("extract-btn").addEventListener("click", async () => {
  const mode = $("schema-mode").value;
  const docId = $("target-doc").value || null;
  const instructions = $("extra-instructions").value.trim();
  const payload = { doc_id: docId, instructions };

  if (mode === "custom") {
    const fields = $("custom-fields")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!fields.length) {
      alert("Enter at least one custom field name.");
      return;
    }
    payload.custom_fields = fields;
  } else {
    payload.preset = mode;
  }

  $("extract-btn").disabled = true;
  $("extract-output").innerHTML = `<p class="font-body-sm text-body-sm text-on-surface-variant text-center py-10">Extracting structured JSON...</p>`;

  try {
    const res = await fetch("/api/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await res.json();
    if (!res.ok) throw new Error(result.detail || "Extraction failed");

    state.lastExtracted = result.data;
    $("download-json-btn").disabled = false;
    $("download-csv-btn").disabled = false;
    $("extract-meta-badge").classList.remove("hidden");
    $("copy-json-btn").classList.remove("hidden");
    addHistory(`Extract: ${mode}`, "extract");

    $("extract-output").innerHTML = `
      <p class="font-label-sm text-label-sm text-on-surface-variant mb-3">
        From ${escapeHtml(result.filenames.join(", "))} (pages: ${result.pages_used.join(", ")})
      </p>
      <pre class="font-mono text-[13px] leading-relaxed text-on-surface overflow-x-auto">${escapeHtml(JSON.stringify(result.data, null, 2))}</pre>
    `;
  } catch (err) {
    $("extract-output").innerHTML = `<p class="font-body-sm text-error text-center py-10">Error: ${escapeHtml(err.message)}</p>`;
  } finally {
    $("extract-btn").disabled = false;
  }
});

$("copy-json-btn").addEventListener("click", async () => {
  if (!state.lastExtracted) return;
  await navigator.clipboard.writeText(JSON.stringify(state.lastExtracted, null, 2));
});

$("download-json-btn").addEventListener("click", () => {
  if (!state.lastExtracted) return;
  const blob = new Blob([JSON.stringify(state.lastExtracted, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "extracted_data.json";
  a.click();
  URL.revokeObjectURL(url);
});

$("download-csv-btn").addEventListener("click", async () => {
  if (!state.lastExtracted) return;
  const res = await fetch("/api/extract/csv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ data: state.lastExtracted }),
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "extracted_data.csv";
  a.click();
  URL.revokeObjectURL(url);
});

// --- Vision Analyzer ---
$("vision-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = $("vision-file").files[0];
  const prompt = $("vision-prompt").value.trim();
  if (!file) return;

  $("vision-output").innerHTML = `<p class="font-body-sm text-body-sm text-on-surface-variant text-center py-10">Analyzing image...</p>`;
  const form = new FormData();
  form.append("file", file);
  form.append("prompt", prompt);

  try {
    const res = await fetch("/api/vision", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Vision failed");
    addHistory(`Vision: ${file.name}`, "vision");
    $("vision-output").innerHTML = `<pre class="font-body-md text-body-md text-on-surface whitespace-pre-wrap">${escapeHtml(data.analysis)}</pre>`;
  } catch (err) {
    $("vision-output").innerHTML = `<p class="font-body-sm text-error text-center py-10">Error: ${escapeHtml(err.message)}</p>`;
  }
});

// Init
refreshHealth();
loadDocuments();
