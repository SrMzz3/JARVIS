const SESSION_KEY = "jarvis_active_session";
let SESSION = (() => { try { return localStorage.getItem(SESSION_KEY) || "main"; } catch { return "main"; } })();
function setSession(id) {
  SESSION = id;
  try { localStorage.setItem(SESSION_KEY, id); } catch {}
}
const $ = (selector) => document.querySelector(selector);
const messagesEl = $("#messages");
const input = $("#message-input");
const sendButton = $("#send-button");
let busy = false;
let voiceReplyPending = false;
let lastHistory = [];

const THEMES = {
  orbital:{gold:"#5ce1ff",violet:"#3b82ff",bg:"#060a11",panel:"#0d1521"},
  ocean:{gold:"#6fb8ff",violet:"#4a7bd0",bg:"#060b14",panel:"#0c1626"},
  violet:{gold:"#b79cff",violet:"#7c6cf0",bg:"#0a0813",panel:"#141026"},
  emerald:{gold:"#5fe0b0",violet:"#3fb58a",bg:"#060e0c",panel:"#0c1a16"},
  amber:{gold:"#f2c46d",violet:"#d99a45",bg:"#0e0b06",panel:"#1a150c"},
  ruby:{gold:"#ff8a98",violet:"#d0627a",bg:"#0f070a",panel:"#1b0d12"},
  mono:{gold:"#d4dbe5",violet:"#8995a5",bg:"#0a0d11",panel:"#141a21"}
};
function applyTheme(name){
  const theme=THEMES[name]||THEMES.orbital;
  document.documentElement.dataset.theme=THEMES[name]?name:"orbital";
  for(const [key,value] of Object.entries(theme)) document.documentElement.style.setProperty("--theme-"+key,value);
  const selector=$("#theme-select"); if(selector) selector.value=THEMES[name]?name:"orbital";
  if(window.JarvisCore) window.JarvisCore.refreshColors();
}
async function loadTheme(){
  try{
    const data=await api("/api/core/preferences");
    applyTheme(data.theme);
    const voiceEngineSelect=$("#voice-engine");
    if(voiceEngineSelect && ["browser","local"].includes(data.voice_engine)) voiceEngineSelect.value=data.voice_engine;
  } catch(error) {
    if(error?.message !== "Autenticação necessária.") applyTheme("orbital");
  }
}

const inputDialog = $("#jarvis-dialog");
const inputDialogTitle = $("#jarvis-dialog-title");
const inputDialogDescription = $("#jarvis-dialog-description");
const inputDialogFields = $("#jarvis-dialog-fields");
const inputDialogCancel = $("#jarvis-dialog-cancel");
const inputDialogConfirm = $("#jarvis-dialog-confirm");

function requestDialog({title, description = "", fields = [], confirmLabel = "Continuar"}) {
  return new Promise(resolve => {
    inputDialogTitle.textContent = title;
    inputDialogDescription.textContent = description;
    inputDialogConfirm.textContent = confirmLabel;
    inputDialogFields.replaceChildren();
    const controls = {};
    fields.forEach(field => {
      const label = document.createElement("label");
      label.className = "dialog-field";
      label.textContent = field.label;
      const control = document.createElement(field.multiline ? "textarea" : "input");
      control.name = field.name;
      control.placeholder = field.placeholder || "";
      control.value = field.value || "";
      if (!field.multiline) control.type = field.type || "text";
      if (field.maxLength) control.maxLength = field.maxLength;
      control.required = field.required !== false;
      label.append(control);
      inputDialogFields.append(label);
      controls[field.name] = control;
    });
    let settled = false;
    const finish = value => {
      if (settled) return;
      settled = true;
      if (inputDialog.open) inputDialog.close();
      resolve(value);
    };
    inputDialogCancel.onclick = () => finish(null);
    inputDialogConfirm.onclick = () => {
      const values = {};
      for (const field of fields) {
        const value = controls[field.name].value.trim();
        if (field.required !== false && !value) {
          controls[field.name].focus();
          return;
        }
        values[field.name] = value;
      }
      finish(values);
    };
    inputDialog.addEventListener("cancel", event => {
      event.preventDefault();
      finish(null);
    }, {once: true});
    inputDialog.showModal();
    const first = Object.values(controls)[0];
    if (first) first.focus();
    else inputDialogConfirm.focus();
  });
}

function escapeText(value) {
  return String(value ?? "");
}
function timeLabel(value) {
  try { return new Date(value * 1000).toLocaleTimeString("pt-BR", {hour:"2-digit", minute:"2-digit"}); }
  catch { return ""; }
}
let toastTimer = 0;
function toast(message, alert = false) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.toggle("alert", alert);
  el.classList.add("show");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => el.classList.remove("show"), 3000);
}
async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: {"Content-Type":"application/json", ...(options.headers || {})}
  });
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json().catch(() => ({}))
    : {};
  if (!response.ok) {
    const detail = data.detail || (response.status === 401
      ? "Sua sessão expirou. Entre novamente no JARVIS."
      : `O núcleo respondeu com erro HTTP ${response.status}.`);
    // Only the app's own auth middleware means the JARVIS session is invalid.
    // OAuth/provider 401s must not log the user out of JARVIS.
    if (response.status === 401 && data.detail === "Autenticação necessária." && !location.pathname.startsWith("/login")) {
      location.replace("/login?reason=session-expired");
    }
    throw new Error(detail);
  }
  if (!contentType.includes("application/json")) {
    throw new Error("O núcleo respondeu em um formato inesperado. Atualize a página e tente novamente.");
  }
  return data;
}
function renderMessage(item) {
  const user = item.role === "user";
  const wrapper = document.createElement("article");
  wrapper.className = "message" + (user ? " user" : "");
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = user ? "M" : "J";
  const body = document.createElement("div");
  body.className = "message-body";
  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = (user ? "Operador" : "JARVIS") + (item.time ? " · " + timeLabel(item.time) : "");
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = escapeText(item.text);
  body.append(meta, bubble);
  wrapper.append(avatar, body);
  return wrapper;
}
function drawMessages(items) {
  messagesEl.replaceChildren();
  $("#chat-view").classList.toggle("has-messages", items.length > 0);
  if (!items.length) {
    const welcome = document.createElement("div");
    welcome.className = "welcome";
    welcome.innerHTML = '<h3>Como posso ajudar?</h3><p>Envie um comando. O JARVIS executa apenas ações permitidas pelo núcleo.</p><div class="suggestions"><button data-prompt="Que horas são?">Que horas são?</button><button data-prompt="Quanto é 125 * 8?">Calcular</button><button data-prompt="O que você lembra?">Consultar memória</button></div>';
    messagesEl.append(welcome);
    return;
  }
  items.forEach(item => messagesEl.append(renderMessage(item)));
  messagesEl.scrollTop = messagesEl.scrollHeight;
}
function pendingMessage() {
  const wrapper = document.createElement("article");
  wrapper.className = "message pending";
  wrapper.setAttribute("aria-label", "JARVIS está processando");
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = "J";
  const body = document.createElement("div");
  body.className = "message-body";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = "<i></i><i></i><i></i>";
  body.append(bubble);
  wrapper.append(avatar, body);
  return wrapper;
}
function statusPill(ok, label) {
  document.body.dataset.online = String(ok);
  $("#connection-label").textContent = label;
  $("#sidebar-status").textContent = ok ? "Conectado e operacional" : "Servidor indisponível";
  if (window.JarvisCore) window.JarvisCore.setOnline(ok);
}
async function loadStatus() {
  try {
    const data = await api("/api/core/status");
    statusPill(true, "Núcleo online");
    $("#runtime-value").textContent = data.mode;
    $("#autonomy-value").textContent = data.autonomy;
    $("#autonomy-pill").textContent = "Autonomia " + data.autonomy.toLowerCase();
    $("#consultants-value").textContent = !data.consultants_enabled
      ? "Desativados" : (data.providers?.length ? data.providers.join(", ") : "Sem provedor de IA");
    $("#task-count").textContent = data.tasks_total;
    $("#hero-mode").textContent = "Modo " + data.mode.toLowerCase();
  } catch (error) {
    statusPill(false, "Núcleo offline");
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
  const labels = {online:"Operacional",local:"Acesso local",available:"Disponível",connected:"Conectado",planned:"Configuração pendente"};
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
    state.textContent = labels[module.status] || module.status;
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
      action.textContent = module.status === "connected" ? "Abrir serviço" : "Conectar conta";
      action.addEventListener("click", () => openModule(module.id, providers[module.id], module.status === "connected", card));
      actions.append(action);
      if (module.id === "gcalendar" && module.status === "connected") {
        const meet = document.createElement("button"); meet.className = "module-action secondary"; meet.textContent = "Criar link do Meet";
        meet.addEventListener("click", async () => { try { const result = await api("/api/core/meet/create", {method:"POST",body:"{}"}); showModuleResult(card, "GOOGLE MEET", result.meeting_uri || "Link não retornado."); } catch(e) { toast(e.message); } });
        actions.append(meet);
      }
    } else if (module.id === "internet") {
      const action = document.createElement("button"); action.className = "module-action"; action.textContent = "Pesquisar na web";
      action.addEventListener("click", async () => {
        const answer = await requestDialog({title:"Pesquisar na web", description:"O que devo localizar para você?", fields:[{name:"query",label:"Pesquisa",placeholder:"Digite o assunto…",maxLength:300,required:true}],confirmLabel:"Pesquisar"});
        if (!answer) return;
        try { const result = await api("/api/core/search?q="+encodeURIComponent(answer.query)); showModuleResult(card, "PESQUISA · "+answer.query, result.results); }
        catch(e) { toast(e.message); }
      });
      actions.append(action);
    } else if (module.id === "weather") {
      const action = document.createElement("button"); action.className = "module-action"; action.textContent = "Consultar clima";
      action.addEventListener("click", async () => {
        const answer = await requestDialog({title:"Consultar clima", description:"Informe a cidade que deseja consultar.", fields:[{name:"city",label:"Cidade",value:"Campos do Jordão",maxLength:100,required:true}],confirmLabel:"Consultar"});
        if (!answer) return;
        try { const result = await api("/api/external/weather?city="+encodeURIComponent(answer.city)); showModuleResult(card, "CLIMA · "+answer.city, JSON.stringify(result, null, 2)); }
        catch(e) { toast(e.message); }
      });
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
      const answer = await requestDialog({
        title:"Enviar pelo WhatsApp",
        description:"Revise o destinatário e a mensagem. O envio só acontece quando você confirmar neste painel.",
        fields:[
          {name:"to",label:"Número com código do país",placeholder:"5511999999999",maxLength:20,required:true},
          {name:"text",label:"Mensagem",placeholder:"Escreva a mensagem…",multiline:true,maxLength:4000,required:true}
        ],
        confirmLabel:"Enviar mensagem"
      });
      if (!answer) return;
      await api("/api/core/whatsapp/messages", {method:"POST",body:JSON.stringify(answer)});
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
  return ({done:"Concluída",failed:"Falhou",running:"Em execução",pending:"Pendente",paused:"Pausada",interrupted:"Interrompida"})[value] || String(value);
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
  heading.textContent = "Histórico da conversa";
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
function sessionLabel(item) {
  const preview = String(item.preview || "Conversa").replace(/\s+/g, " ").trim();
  return preview.length > 44 ? preview.slice(0, 44) + "…" : preview;
}
function drawSessions(items) {
  const list = $("#session-list");
  list.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "Nenhuma conversa ainda.";
    list.append(empty);
    return;
  }
  items.forEach(item => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "session" + (item.session === SESSION ? " active" : "");
    const title = document.createElement("b");
    title.textContent = sessionLabel(item);
    const meta = document.createElement("small");
    meta.textContent = item.messages + " mensagens";
    button.append(title, meta);
    button.addEventListener("click", async () => {
      setSession(item.session);
      closeDrawers();
      showView("chat");
      try { await loadHistory(); drawSessions(items); } catch (error) { toast(error.message, true); }
    });
    list.append(button);
  });
}
async function loadSessions() {
  try { const data = await api("/api/core/sessions?limit=50"); drawSessions(data.items || []); }
  catch { $("#session-list").replaceChildren(); }
}
function newConversation() {
  setSession("chat_" + Array.from(crypto.getRandomValues(new Uint8Array(8)), b => b.toString(16).padStart(2, "0")).join(""));
  lastHistory = [];
  drawMessages(lastHistory);
  drawMemory(lastHistory);
  document.querySelectorAll("#session-list .session").forEach(item => item.classList.remove("active"));
  closeDrawers();
  showView("chat");
  input.focus();
}
function closeDrawers() {
  $("#history").classList.remove("open");
  $("#telemetry").classList.remove("open");
  $("#scrim").classList.remove("show");
}
function openDrawer(id) {
  closeDrawers();
  $(id).classList.add("open");
  $("#scrim").classList.add("show");
}
async function refreshAll() {
  await loadStatus();
  try { await Promise.all([loadHistory(), loadTasks(), loadModules(), loadSystem(), loadSessions()]); }
  catch (error) { toast(error.message, true); }
}
async function sendMessage(message) {
  if (busy || !message.trim()) return;
  busy = true;
  sendButton.disabled = true;
  input.disabled = true;
  const optimistic = [...lastHistory, {role:"user", text:message.trim(), time:Date.now()/1000}];
  drawMessages(optimistic);
  messagesEl.append(pendingMessage());
  messagesEl.scrollTop = messagesEl.scrollHeight;
  try {
    const result = await api("/api/core/chat", {
      method:"POST",
      body:JSON.stringify({message:message.trim(), session:SESSION})
    });
    // The core response is authoritative. A secondary dashboard refresh must
    // never discard a successful answer or prevent its voice playback.
    if (result.text) {
      lastHistory = [...optimistic, {role:"jarvis", text:result.text, time:Date.now()/1000}];
      drawMessages(lastHistory);
      if (voiceEnabled) speakText(result.text);
      else if (window.JarvisCore) window.JarvisCore.pulse("responding", Math.min(6000, 1400 + result.text.length * 16));
    }
    if (result.kind === "failed") toast("O núcleo não conseguiu concluir essa ação.", true);
    const refreshes = await Promise.allSettled([loadHistory(), loadTasks(), loadStatus(), loadSessions()]);
    if (refreshes.some(item => item.status === "rejected")) {
      toast("Resposta recebida. Alguns painéis não conseguiram atualizar.", true);
    }
    voiceReplyPending = false;
  } catch (error) {
    voiceReplyPending = false;
    toast(error.message, true);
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
const VIEWS = ["chat", "activity", "memory", "modules", "intelligence", "settings"];
const TITLES = {chat:"Command Center",activity:"Atividades",memory:"Memória",modules:"Módulos",intelligence:"Inteligência",settings:"Ajustes"};
function showView(view) {
  document.querySelectorAll(".nav-item").forEach(item => item.classList.toggle("active", item.dataset.view === view));
  VIEWS.forEach(name => {
    const section = $("#" + name + "-view");
    if (section) section.classList.toggle("hidden", view !== name);
  });
  $("#page-title").textContent = TITLES[view];
  if (view === "activity") loadTasks().catch(error => toast(error.message, true));
  if (view === "memory") loadHistory().catch(error => toast(error.message, true));
  if (view === "modules") loadModules().catch(error => toast(error.message, true));
}
document.querySelectorAll(".nav-item").forEach(button => {
  button.addEventListener("click", () => { closeDrawers(); showView(button.dataset.view); });
});
$("#new-chat").addEventListener("click", newConversation);
$("#history-toggle").addEventListener("click", () => openDrawer("#history"));
$("#history-close").addEventListener("click", closeDrawers);
$("#telemetry-toggle").addEventListener("click", () => openDrawer("#telemetry"));
$("#telemetry-close").addEventListener("click", closeDrawers);
$("#scrim").addEventListener("click", closeDrawers);
document.addEventListener("keydown", event => { if (event.key === "Escape") closeDrawers(); });
$("#refresh-button").addEventListener("click", () => {
  const button = $("#refresh-button");
  button.classList.add("spin");
  refreshAll().then(() => toast("Painel atualizado.")).finally(() => button.classList.remove("spin"));
});
$("#activity-refresh").addEventListener("click", () => loadTasks().then(() => toast("Atividades atualizadas.")));
loadTheme();
refreshAll();
const themeSelect=$("#theme-select");
if(themeSelect) themeSelect.addEventListener("change",async()=>{try{const saved=await api("/api/core/preferences",{method:"PUT",body:JSON.stringify({theme:themeSelect.value})});applyTheme(saved.theme);toast("Paleta salva na sua conta.");}catch(error){toast(error.message,true);}});
const voiceEngineSelect=$("#voice-engine");
if(voiceEngineSelect) voiceEngineSelect.addEventListener("change",async()=>{
  try {
    await api("/api/core/preferences",{method:"PUT",body:JSON.stringify({voice_engine:voiceEngineSelect.value})});
    toast("Preferência de voz salva na sua conta.");
  } catch(error) { toast("Não consegui salvar a preferência: "+error.message,true); }
});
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
    toast("Não foi possível encerrar a sessão.", true);
  }
});
