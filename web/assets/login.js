const form = document.querySelector("#login-form");
const errorBox = document.querySelector("#login-error");
const submit = document.querySelector("#login-submit");
const password = document.querySelector("#password");
const modeSwitch = document.querySelector("#mode-switch");
const cookieDialog = document.querySelector("#jarvis-cookie-dialog");
const COOKIE_CONSENT_KEY = "jarvis_essential_cookie_consent_v1";
let registering = false;
let cookieConsent = (() => {
  try { return localStorage.getItem(COOKIE_CONSENT_KEY) === "accepted"; }
  catch (_) { return false; }
})();

function openCookieDialog() {
  if (!cookieDialog.open) cookieDialog.showModal();
}
function saveCookieConsent(value) {
  cookieConsent = value;
  try { localStorage.setItem(COOKIE_CONSENT_KEY, value ? "accepted" : "declined"); }
  catch (_) {}
  cookieDialog.close();
  errorBox.textContent = value ? "" : "Sem o cookie essencial, não consigo manter sua autenticação. Você pode rever a escolha em Preferências de cookies.";
}

document.querySelector("#cookie-accept").addEventListener("click", () => saveCookieConsent(true));
document.querySelector("#cookie-decline").addEventListener("click", () => saveCookieConsent(false));
document.querySelector("#cookie-settings").addEventListener("click", openCookieDialog);
if (!cookieConsent) openCookieDialog();

// When the app redirects here after a 401, show what the browser and Neon see.
// This prevents an invisible login loop and avoids asking users to recreate accounts.
if (new URLSearchParams(window.location.search).get("reason") === "session-expired") {
  fetch("/auth/session", {credentials: "same-origin", cache: "no-store"})
    .then(response => response.json().then(data => ({ok: response.ok, data})))
    .then(({ok, data}) => {
      if (!ok) throw new Error("Não foi possível consultar o estado da sessão.");
      if (data.authenticated) {
        errorBox.textContent = "A sessão está válida neste momento. O redirecionamento anterior foi indevido; atualize a página inicial. Não precisa criar outra conta.";
      } else if (data.cookie_present && !data.session_found) {
        const db = data.database_fingerprint ? " | banco " + data.database_fingerprint : "";
        errorBox.textContent = "Diagnóstico: cookie recebido, sessão ausente; " + (data.active_sessions ?? "?") + " sessões ativas no banco" + db + ". Não recrie sua conta. Envie este diagnóstico ao suporte.";
      } else {
        errorBox.textContent = "Diagnóstico: o navegador não enviou o cookie de sessão. Verifique se os cookies próprios deste site estão permitidos. Sua conta existente não precisa ser recriada.";
      }
    })
    .catch(() => { errorBox.textContent = "Não consegui consultar a sessão agora. Sua conta não precisa ser recriada; tente entrar novamente."; });
}

document.querySelector("#reveal-password").addEventListener("click", () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  document.querySelector("#reveal-password").setAttribute("aria-pressed", String(show));
});

modeSwitch.addEventListener("click", () => {
  registering = !registering;
  errorBox.textContent = "";
  document.querySelector("#confirm-field").hidden = !registering;
  document.querySelector("#confirm-password").required = registering;
  document.querySelector("#form-title").textContent = registering ? "Crie sua conta." : "Bem-vindo de volta.";
  document.querySelector("#form-subtitle").textContent = registering ? "Seu espaço e seus dados serão individuais." : "Entre na sua conta para continuar.";
  submit.querySelector("span").textContent = registering ? "Criar conta e entrar" : "Entrar";
  modeSwitch.innerHTML = registering ? 'Já tem uma conta? <b>Entrar</b>' : 'Ainda não tem conta? <b>Criar conta</b>';
  password.autocomplete = registering ? "new-password" : "current-password";
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  errorBox.textContent = "";
  if (!cookieConsent) {
    errorBox.textContent = "Preciso da sua autorização para usar o cookie essencial de autenticação.";
    openCookieDialog();
    return;
  }
  if (registering && password.value !== document.querySelector("#confirm-password").value) {
    errorBox.textContent = "As senhas não coincidem.";
    return;
  }
  submit.disabled = true;
  if (window.JarvisCore) window.JarvisCore.pulse("processing", 20000);
  submit.querySelector("span").textContent = registering ? "Criando conta…" : "Autenticando…";
  try {
    const response = await fetch(registering ? "/auth/register" : "/auth/login", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        username: document.querySelector("#username").value.trim(),
        password: password.value,
        remember: document.querySelector("#remember").checked
      })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Não foi possível concluir.");
    const sessionResponse = await fetch("/auth/session", {credentials: "same-origin", cache: "no-store"});
    const session = await sessionResponse.json().catch(() => ({}));
    if (!sessionResponse.ok || !session.authenticated) {
      if (session.cookie_present) {
        throw new Error("O navegador enviou o cookie, mas o banco não encontrou a sessão. Sua conta foi criada; não crie outra. Tente entrar novamente e, se persistir, envie este diagnóstico: cookie recebido / sessão ausente.");
      }
      throw new Error("O navegador não enviou o cookie de sessão. Permita cookies próprios para este site e tente entrar novamente. Sua conta já pode ter sido criada; não tente cadastrá-la de novo.");
    }
    window.location.replace("/");
  } catch (error) {
    errorBox.textContent = error.message || "Falha ao conectar com o servidor.";
  } finally {
    if (window.JarvisCore) window.JarvisCore.pulse("idle", 0);
    submit.disabled = false;
    submit.querySelector("span").textContent = registering ? "Criar conta e entrar" : "Entrar";
  }
});
