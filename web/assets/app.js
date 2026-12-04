const SESSION = "main";
const $ = (selector) => document.querySelector(selector);
const messagesEl = $("#messages");
const input = $("#message-input");
const sendButton = $("#send-button");
let busy = false;
let voiceReplyPending = false;
let lastHistory = [];

const THEMES = {
  orbital:{gold:"#62d9ff",violet:"#8295ff",bg:"#090d17",panel:"#101827"},
  violet:{gold:"#c4a3ff",violet:"#8e72df",bg:"#100b1b",panel:"#1b1430"},
  emerald:{gold:"#6fe0b0",violet:"#75b9a0",bg:"#081610",panel:"#10251c"},
  amber:{gold:"#f0c36b",violet:"#c58b55",bg:"#171108",panel:"#282012"},
  ruby:{gold:"#ff8295",violet:"#c66b91",bg:"#190a12",panel:"#2b1420"},
  ocean:{gold:"#68c9e8",violet:"#568fbf",bg:"#07131d",panel:"#102536"},
  mono:{gold:"#d4dbe5",violet:"#8995a5",bg:"#0d1015",panel:"#1a2029"}
};
function applyTheme(name){
  const theme=THEMES[name]||THEMES.orbital;
  document.documentElement.dataset.theme=THEMES[name]?name:"orbital";
  for(const [key,value] of Object.entries(theme)) document.documentElement.style.setProperty("--theme-"+key,value);
  const selector=$("#theme-select"); if(selector) selector.value=THEMES[name]?name:"orbital";
}
async function loadTheme(){
  try{const data=await api("/api/core/preferences");applyTheme(data.theme);}
  catch{applyTheme("orbital");}
}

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
async function loadSystem() {
  const data = await api("/api/core/system");
  $("#cpu-load").textContent = data.cpu_load_1m == null ? "N/D" : String(data.cpu_load_1m);
  $("#ram-usage").textContent = data.ram_percent == null
    ? "N/D" : data.ram_used_mb + " / " + data.ram_total_mb + " MB · " + data.ram_percent + "%";
  $("#disk-usage").textContent = data.disk_percent == null
    ? "N/D" : data.disk_used_gb + " / " + data.disk_total_gb + " GB · " + data.disk_percent + "%";
}
async function loadModules() {
  const data = await api("/api/core/modules");
  const grid = $("#module-grid");
  if (!grid) return;
  grid.replaceChildren();
  const icons = {core:"✧",computer:"⌘",voice:"◖",github:"⌂",vscode:"⌘",gmail:"✉",gcalendar:"◷",zoom:"◉",whatsapp:"◌",games:"◇",internet:"◎",weather:"☼"};
  const labels = {online:"OPERACIONAL",local:"ACESSO LOCAL",available:"DISPONÍVEL",connected:"CONECTADO",planned:"CONFIGURAÇÃO PENDENTE"};
  data.items.forEach(module => {
    const card = document.createElement("article");
    card.className = "module-card";
    const top = document.createElement("div");
    top.className = "module-card-top";
    const icon = document.createElement("span");
    icon.className = "module-icon";
    icon.textContent = icons[module.id] || "◈";
    const state = document.createElement("span");
    state.className = "state-label " + (["online","local","available","connected"].includes(module.status) ? "state-local" : "state-off");
    state.textContent = labels[module.status] || module.status.toUpperCase();
    top.append(icon, state);
    const group = document.createElement("div");
    group.className = "section-kicker";
    group.textContent = module.group;
    const title = document.createElement("h3");
    title.textContent = module.name;
    const description = document.createElement("p");
    description.textContent = module.description;
    const detail = document.createElement("small");
    detail.textContent = module.detail;
    card.append(top, group, title, description, detail);
    const actions = document.createElement("div"); actions.className = "module-actions";
    const providers = {gmail:"google",gcalendar:"google",github:"github",zoom:"zoom",whatsapp:"whatsapp"};
    if (providers[module.id]) {
      const action = document.createElement("button"); action.className = "module-action";
      action.textContent = module.status === "connected" ? "ABRIR SERVIÇO" : "CONECTAR CONTA";
      action.addEventListener("click", () => openModule(module.id, providers[module.id], module.status === "connected", card));
      actions.append(action);
      if (module.id === "gcalendar" && module.status === "connected") {
        const meet = document.createElement("button"); meet.className = "module-action secondary"; meet.textContent = "CRIAR LINK MEET";
        meet.addEventListener("click", async () => { try { const result = await api("/api/core/meet/create", {method:"POST",body:"{}"}); showModuleResult(card, "GOOGLE MEET", result.meeting_uri || "Link não retornado."); } catch(e) { toast(e.message); } });
        actions.append(meet);
      }
    } else if (module.id === "internet") {
      const action = document.createElement("button"); action.className = "module-action"; action.textContent = "PESQUISAR NA WEB";
      action.addEventListener("click", async () => { const q = window.prompt("O que devo pesquisar?"); if (!q) return; try { const result = await api("/api/core/search?q="+encodeURIComponent(q)); showModuleResult(card, "PESQUISA · "+q, result.results); } catch(e) { toast(e.message); } });
      actions.append(action);
    } else if (module.id === "weather") {
      const action = document.createElement("button"); action.className = "module-action"; action.textContent = "CONSULTAR CLIMA";
      action.addEventListener("click", async () => { const city = window.prompt("Qual cidade?", "Campos do Jordão"); if (!city) return; try { const result = await api("/api/external/weather?city="+encodeURIComponent(city)); showModuleResult(card, "CLIMA · "+city, JSON.stringify(result, null, 2)); } catch(e) { toast(e.message); } });
      actions.append(action);
    }
    if (actions.childElementCount) card.append(actions);
    grid.append(card);
  });
}
function showModuleResult(card, title, text) {
  let result = card.querySelector(".module-result");
  if (!result) { result = document.createElement("pre"); result.className = "module-result"; card.append(result); }
  result.textContent = title + "\n\n" + String(text || "Nenhum resultado.");
}
async function openModule(id, provider, connected, card) {
  try {
    if (!connected) {
      const auth = await api("/api/core/oauth/"+provider+"/authorize");
      window.location.assign(auth.authorization_url);
      return;
    }
    if (id === "whatsapp") {
      const to = window.prompt("Número do destinatário com código do país:"); if (!to) return;
      const text = window.prompt("Mensagem a enviar:"); if (!text) return;
      if (!window.confirm("Confirmar envio desta mensagem pelo WhatsApp Business?\n\n"+text)) return;
      await api("/api/core/whatsapp/messages", {method:"POST",body:JSON.stringify({to,text})});
      toast("Mensagem enviada pela WhatsApp Business Platform."); return;
    }
    const paths = {gmail:"/api/core/gmail/messages?query=in%3Ainbox&limit=10",gcalendar:"/api/core/calendar/events?limit=20",github:"/api/core/github/repos?limit=20",zoom:"/api/core/zoom/meetings?limit=20"};
    const data = await api(paths[id]);
    showModuleResult(card, "DADOS · "+id.toUpperCase(), JSON.stringify(data.items || [], null, 2));
  } catch (error) { toast(error.message); }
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
  try { await Promise.all([loadHistory(), loadTasks(), loadModules(), loadSystem()]); }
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
    ["chat", "activity", "memory", "modules", "intelligence"].forEach(name => {
      const section = $("#" + name + "-view");
      if (section) section.classList.toggle("hidden", view !== name);
    });
    $("#page-title").textContent = ({chat:"Command Center",activity:"Atividades",memory:"Memória",modules:"Módulos",intelligence:"Inteligência"})[view];
    if (view === "activity") loadTasks().catch(error => toast(error.message));
    if (view === "memory") loadHistory().catch(error => toast(error.message));
    if (view === "modules") loadModules().catch(error => toast(error.message));
  });
});
$("#refresh-button").addEventListener("click", () => refreshAll().then(() => toast("Painel atualizado.")));
$("#activity-refresh").addEventListener("click", () => loadTasks().then(() => toast("Atividades atualizadas.")));
loadTheme();
refreshAll();
const themeSelect=$("#theme-select");
if(themeSelect) themeSelect.addEventListener("change",async()=>{try{const saved=await api("/api/core/preferences",{method:"PUT",body:JSON.stringify({theme:themeSelect.value})});applyTheme(saved.theme);toast("Paleta salva na sua conta.");}catch(error){toast(error.message);}});
window.setInterval(() => { loadStatus(); loadSystem().catch(() => {}); }, 15000);


// End the authenticated browser session without exposing credentials to the client.
const logoutButton = document.querySelector("#logout-button");
if (logoutButton) logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true;
  try {
    await fetch("/auth/logout", {method: "POST"});
    window.location.replace("/login");
  } catch {
    logoutButton.disabled = false;
    toast("Não foi possível encerrar a sessão.");
  }
});
