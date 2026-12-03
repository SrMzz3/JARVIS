(() => {
  const isStandalone = window.matchMedia("(display-mode: standalone)").matches
    || window.navigator.standalone === true;

  const banner = document.createElement("div");
  banner.id = "mobile-connectivity";
  banner.setAttribute("role", "status");
  banner.setAttribute("aria-live", "polite");
  banner.style.cssText = "display:none;position:sticky;top:0;z-index:1000;padding:9px 14px;text-align:center;font:11px system-ui,sans-serif;letter-spacing:.2px;background:#172b40;color:#bfeeff;border-bottom:1px solid #62d9ff44;padding-top:calc(9px + env(safe-area-inset-top));";
  document.body.prepend(banner);

  const updateConnection = () => {
    if (navigator.onLine) {
      banner.textContent = "CONEXÃO RESTABELECIDA · sincronização disponível";
      banner.style.display = "block";
      banner.style.background = "#123528";
      banner.style.color = "#c8f7df";
      window.setTimeout(() => {
        if (navigator.onLine) banner.style.display = "none";
      }, 2600);
    } else {
      banner.textContent = "MODO OFFLINE · interface disponível; respostas do núcleo aguardam conexão";
      banner.style.display = "block";
      banner.style.background = "#3a2b17";
      banner.style.color = "#ffe2ae";
    }
  };
  window.addEventListener("offline", updateConnection);
  window.addEventListener("online", updateConnection);
  if (!navigator.onLine) updateConnection();

  let installPrompt = null;
  const installButton = document.createElement("button");
  installButton.type = "button";
  installButton.id = "install-jarvis-app";
  installButton.textContent = isStandalone ? "APP INSTALADO" : "INSTALAR APP";
  installButton.style.cssText = "display:none;align-items:center;gap:7px;padding:8px 11px;border:1px solid #62d9ff55;border-radius:8px;background:#10283c;color:#c8f5ff;font:8px ui-monospace,monospace;letter-spacing:.8px;";
  const target = document.querySelector(".top-actions") || document.querySelector("#login-form");
  if (target) target.append(installButton);

  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    installPrompt = event;
    installButton.textContent = "INSTALAR JARVIS";
    installButton.style.display = "inline-flex";
  });
  window.addEventListener("appinstalled", () => {
    installPrompt = null;
    installButton.textContent = "APP INSTALADO";
    installButton.style.display = "inline-flex";
    installButton.disabled = true;
  });
  installButton.addEventListener("click", async () => {
    if (!installPrompt) {
      banner.textContent = "No Chrome: menu ⋮ → Instalar app ou Adicionar à tela inicial.";
      banner.style.display = "block";
      return;
    }
    installPrompt.prompt();
    await installPrompt.userChoice;
    installPrompt = null;
    installButton.style.display = "none";
  });

  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", {scope: "/"})
        .catch(error => console.warn("JARVIS offline shell could not be installed:", error));
    }, {once: true});
  }
})();
