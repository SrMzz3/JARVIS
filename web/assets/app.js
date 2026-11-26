const SESSION = "main";
const $ = (selector) => document.querySelector(selector);
const messagesEl = $("#messages");
const input = $("#message-input");
const sendButton = $("#send-button");
let busy = false;
let voiceReplyPending = false;
let lastHistory = [];

function escapeText(value) {
  return String(value ?? "");
}
function timeLabel(value) {
  try { return new Date(value * 1000).toLocaleTimeString("pt-BR", {hour:"2-digit", minute:"2-digit"}); }
  catch { return ""; }
}
function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.add("show");
  window.setTimeout(() => el.classList.remove("show"), 2600);
}
async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: {"Content-Type":"application/json", ...(options.headers || {})},
    ...options
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "Falha na comunicação com o núcleo.");
  return data;
}
function renderMessage(item) {
  const user = item.role === "user";
  const wrapper = document.createElement("article");
  wrapper.className = "message" + (user ? " user" : "");
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = user ? "M" : "✧";
  const body = document.createElement("div");
  body.className = "message-body";
  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = (user ? "OPERADOR" : "JARVIS") + (item.time ? " · " + timeLabel(item.time) : "");
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = escapeText(item.text);
  body.append(meta, bubble);
  wrapper.append(avatar, body);
  return wrapper;
}
function drawMessages(items) {
  messagesEl.replaceChildren();
  if (!items.length) {
    const welcome = document.createElement("div");
    welcome.className = "welcome";
    welcome.innerHTML = '<div class="welcome-symbol">✧</div><h3>Como posso ajudar?</h3><p>Envie um comando. O JARVIS executará apenas ações permitidas pelo núcleo.</p><div class="suggestions"><button data-prompt="Que horas são?">Que horas são?</button><button data-prompt="Quanto é 125 * 8?">Calcular</button><button data-prompt="O que você lembra?">Consultar memória</button></div>';
    messagesEl.append(welcome);
    return;
  }
  items.forEach(item => messagesEl.append(renderMessage(item)));
  messagesEl.scrollTop = messagesEl.scrollHeight;
}
function statusPill(ok, label) {
  $("#connection-dot").style.background = ok ? "var(--green)" : "#dc7777";
  $("#connection-dot").style.boxShadow = ok ? "0 0 9px rgba(117,213,160,.7)" : "0 0 8px #dc7777";
  $("#connection-label").textContent = label;
  $("#sidebar-status").textContent = ok ? "Conectado e operacional" : "Servidor indisponível";
}
async function loadStatus() {
  try {
    const data = await api("/api/core/status");
    statusPill(true, "NÚCLEO ONLINE");
    $("#runtime-value").textContent = data.mode.toUpperCase();
    $("#autonomy-value").textContent = data.autonomy.toUpperCase();
    $("#autonomy-pill").textContent = "AUTONOMIA " + data.autonomy.toUpperCase();
    $("#consultants-value").textContent = data.consultants_enabled ? "ATIVOS" : "DESATIVADOS";
    $("#task-count").textContent = data.tasks_total;
    $("#hero-mode").textContent = "MODO " + data.mode.toUpperCase();
  } catch (error) {
    statusPill(false, "NÚCLEO OFFLINE");
    $("#sidebar-status").textContent = error.message;
  }
}
async function loadHistory() {
  const data = await api("/api/core/history?session=" + SESSION + "&limit=100");
  lastHistory = data.items;
  drawMessages(lastHistory);
  drawMemory(lastHistory);
}
function statusName(value) {
  return ({done:"CONCLUÍDA",failed:"FALHOU",running:"EM EXECUÇÃO",pending:"PENDENTE",paused:"PAUSADA",interrupted:"INTERROMPIDA"})[value] || String(value).toUpperCase();
}
function drawTasks(items) {
  $("#task-badge").textContent = items.length;
  const list = $("#task-list");
  const activity = $("#activity-list");
  list.replaceChildren();
  activity.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Nenhuma tarefa registrada ainda.";
    list.append(empty);
    activity.append(empty.cloneNode(true));
    return;
  }
  items.forEach(task => {
    const item = document.createElement("div");
    item.className = "task-item";
    const title = document.createElement("div");
    title.className = "task-title";
    title.textContent = task.goal;
    const meta = document.createElement("div");
    meta.className = "task-meta";
    const state = document.createElement("span");
    state.className = "task-status " + task.status;
    state.textContent = statusName(task.status);
    const id = document.createElement("span");
    id.textContent = task.id;
    meta.append(state, id);
    item.append(title, meta);
    list.append(item);

    const row = document.createElement("div");
    row.className = "activity-row";
    const mark = document.createElement("div");
    mark.className = "activity-mark";
    mark.textContent = task.status === "done" ? "✓" : task.status === "failed" ? "!" : "⌁";
    const details = document.createElement("div");
    const heading = document.createElement("b");
    heading.textContent = task.goal;
    const desc = document.createElement("p");
    desc.textContent = statusName(task.status) + " · " + task.steps.length + " etapa(s)";
    details.append(heading, desc);
    row.append(mark, details);
    activity.append(row);
  });
}
async function loadTasks() {
  const data = await api("/api/core/tasks?limit=30");
  drawTasks(data.items);
}
function drawMemory(items) {
  const el = $("#memory-history");
  el.replaceChildren();
  const heading = document.createElement("div");
  heading.className = "section-kicker";
  heading.textContent = "HISTÓRICO DA SESSÃO";
  el.append(heading);
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "Ainda não há registros nesta sessão.";
    el.append(empty);
    return;
  }
  items.slice(-8).reverse().forEach(item => {
    const row = document.createElement("div");
    row.className = "activity-row";
    const mark = document.createElement("div");
    mark.className = "activity-mark";
    mark.textContent = item.role === "user" ? "M" : "✧";
    const detail = document.createElement("div");
    const title = document.createElement("b");
    title.textContent = item.role === "user" ? "Operador" : "JARVIS";
    const text = document.createElement("p");
    text.textContent = item.text;
    detail.append(title, text);
    row.append(mark, detail);
    el.append(row);
  });
}
async function refreshAll() {
  await loadStatus();
  try { await Promise.all([loadHistory(), loadTasks()]); }
  catch (error) { toast(error.message); }
}
async function sendMessage(message) {
  if (busy || !message.trim()) return;
  busy = true;
  sendButton.disabled = true;
  input.disabled = true;
  const optimistic = [...lastHistory, {role:"user", text:message.trim(), time:Date.now()/1000}];
  drawMessages(optimistic);
  try {
    const result = await api("/api/core/chat", {
      method:"POST",
      body:JSON.stringify({message:message.trim(), session:SESSION})
    });
    await Promise.all([loadHistory(), loadTasks(), loadStatus()]);
    if (result.kind === "failed") toast("O núcleo bloqueou ou não concluiu a ação.");
    if (voiceReplyPending && result.text) speakText(result.text);
    voiceReplyPending = false;
  } catch (error) {
    voiceReplyPending = false;
    toast(error.message);
    await loadHistory().catch(() => {});
  } finally {
    busy = false;
    sendButton.disabled = false;
    input.disabled = false;
    input.focus();
  }
}
$("#chat-form").addEventListener("submit", event => {
  event.preventDefault();
  const value = input.value;
  input.value = "";
  input.style.height = "auto";
  sendMessage(value);
});
input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("#chat-form").requestSubmit();
  }
});
input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 130) + "px";
});
document.addEventListener("click", event => {
  const prompt = event.target.closest("[data-prompt]");
  if (prompt) {
    const value = prompt.dataset.prompt;
    input.value = "";
    sendMessage(value);
  }
});
document.querySelectorAll(".nav-item").forEach(button => {
  button.addEventListener("click", () => {
    const view = button.dataset.view;
    document.querySelectorAll(".nav-item").forEach(item => item.classList.toggle("active", item === button));
    $("#chat-view").classList.toggle("hidden", view !== "chat");
    $("#activity-view").classList.toggle("hidden", view !== "activity");
    $("#memory-view").classList.toggle("hidden", view !== "memory");
    $("#page-title").textContent = ({chat:"Command Center",activity:"Atividades",memory:"Memória"})[view];
    if (view === "activity") loadTasks().catch(error => toast(error.message));
    if (view === "memory") loadHistory().catch(error => toast(error.message));
  });
});
$("#refresh-button").addEventListener("click", () => refreshAll().then(() => toast("Painel atualizado.")));
$("#activity-refresh").addEventListener("click", () => loadTasks().then(() => toast("Atividades atualizadas.")));
refreshAll();
window.setInterval(loadStatus, 15000);
