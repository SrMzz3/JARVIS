// Reconhecimento de voz do JARVIS: navegador (aprimorado) ou Vosk/WASM (local e privado).
let voiceEnabled = false;
let voiceStarting = false;
let voiceSpeaking = false;
let speechSource = null;
let speechRequestId = 0;
let playbackContext = null;
let wakeArmed = false;
let wakeTimer = null;
let voiceModel = null;
let recognizer = null;
let micStream = null;
let audioContext = null;
let audioSource = null;
let processor = null;
let silentGain = null;
let recognition = null;
let browserRestartTimer = null;
const voiceEngine = $("#voice-engine");

const VOICE_MODEL_URL = "/assets/models/vosk-model-small-pt-0.3.tar.gz";
const voiceToggle = $("#voice-toggle");
const voiceLabel = $("#voice-toggle-label");
const voiceState = $("#voice-state");
const voiceStop = $("#voice-stop");
const voiceDevice = $("#voice-device");
const VOICE_DEVICE_KEY = "jarvis_voice_device";
if (voiceDevice) {
  try { voiceDevice.value = localStorage.getItem(VOICE_DEVICE_KEY) || ""; } catch (_) {}
}
const voiceMeterFill = $("#voice-meter-fill");

async function refreshInputDevices(selectedId = "") {
  if (!voiceDevice || !navigator.mediaDevices?.enumerateDevices) return;
  const devices = (await navigator.mediaDevices.enumerateDevices()).filter(device => device.kind === "audioinput");
  const preferred = selectedId || voiceDevice.value;
  voiceDevice.replaceChildren();
  devices.forEach((device, index) => {
    const option = document.createElement("option");
    option.value = device.deviceId;
    option.textContent = device.label || `Microfone ${index + 1}`;
    voiceDevice.append(option);
  });
  if (preferred && devices.some(device => device.deviceId === preferred)) voiceDevice.value = preferred;
  else if (devices[0]) voiceDevice.value = devices[0].deviceId;
  voiceDevice.disabled = devices.length < 2;
}

function setVoiceState(message, active = voiceEnabled) {
  voiceState.textContent = message;
  voiceToggle.classList.toggle("listening", active);
  voiceToggle.setAttribute("aria-pressed", String(active));
  voiceLabel.textContent = active ? "Escuta ativada" : "Ativar escuta";
}

function normalizeSpeech(value) {
  return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .toLowerCase().replace(/[^a-z0-9\s]/g, " ").replace(/\s+/g, " ").trim();
}

// Aceita variações comuns da pronúncia de "Jarvis", inclusive quando o
// reconhecedor separa a palavra em duas ou acrescenta um som de "dj".
function editDistance(a, b) {
  const row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    let diagonal = row[0];
    row[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const above = row[j];
      row[j] = Math.min(row[j] + 1, row[j - 1] + 1, diagonal + (a[i - 1] === b[j - 1] ? 0 : 1));
      diagonal = above;
    }
  }
  return row[b.length];
}

function findWakeWord(value) {
  const normalized = normalizeSpeech(value);
  if (!normalized) return null;
  const words = normalized.split(" ");
  const aliases = ["jarvis", "javis", "jarves", "jardis", "jarvys", "jarvix", "djavis", "djarvis"];
  for (let start = 0; start < Math.min(words.length, 4); start++) {
    for (let count = 1; count <= 2 && start + count <= words.length; count++) {
      const candidate = words.slice(start, start + count).join("");
      const phonetic = candidate.startsWith("dj") ? candidate.slice(1) : candidate;
      const exact = aliases.includes(candidate) || aliases.includes(phonetic);
      const close = aliases.some(alias => editDistance(phonetic, alias) <= 1);
      if (exact || close) {
        return {
          command: words.slice(start + count).join(" "),
          heard: words.slice(start, start + count).join(" ")
        };
      }
    }
  }
  return null;
}

async function loadVoiceModel() {
  if (voiceModel) return voiceModel;
  if (!window.Vosk?.createModel) {
    throw new Error("O motor local de voz não carregou. Atualize a página.");
  }
  setVoiceState("Carregando o reconhecimento local (primeiro uso)…", false);
  voiceModel = await window.Vosk.createModel(VOICE_MODEL_URL);
  return voiceModel;
}

function stopSpeech() {
  speechRequestId += 1;
  if (speechSource) {
    speechSource.onended = null;
    try { speechSource.stop(); } catch (_) {}
    try { speechSource.disconnect(); } catch (_) {}
    speechSource = null;
  }
  voiceSpeaking = false;
  voiceStop.classList.add("hidden");
}

function ensurePlaybackContext() {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error("Este navegador não oferece reprodução de áudio compatível.");
  if (!playbackContext || playbackContext.state === "closed") {
    playbackContext = new AudioContextClass();
  }
  return playbackContext;
}

async function speakText(text) {
  if (!voiceEnabled || !text) return;
  stopSpeech();
  const requestId = speechRequestId;
  if (voiceEngine?.value === "browser") stopBrowserRecognition();
  voiceSpeaking = true;
  voiceStop.classList.remove("hidden");
  setVoiceState("JARVIS está preparando a resposta em voz…");

  const finish = () => {
    if (requestId !== speechRequestId) return;
    if (speechSource) {
      try { speechSource.disconnect(); } catch (_) {}
      speechSource = null;
    }
    voiceSpeaking = false;
    voiceStop.classList.add("hidden");
    if (voiceEnabled) {
      setVoiceState(wakeArmed ? "Pode falar o comando." : idleVoiceMessage());
      if (voiceEngine?.value === "browser") startBrowserRecognition();
    }
  };

  try {
    const response = await fetch("/api/core/speech", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "audio/mpeg" },
      body: JSON.stringify({ text: String(text).slice(0, 3500) })
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.detail || `Serviço de voz indisponível (${response.status}).`);
    }
    const context = ensurePlaybackContext();
    const audioData = await response.arrayBuffer();
    if (requestId !== speechRequestId) return;
    await context.resume();
    const audioBuffer = await context.decodeAudioData(audioData);
    if (requestId !== speechRequestId) return;
    speechSource = context.createBufferSource();
    speechSource.buffer = audioBuffer;
    speechSource.connect(context.destination);
    speechSource.onended = finish;
    speechSource.start(0);
    setVoiceState("JARVIS está falando…");
  } catch (error) {
    if (requestId !== speechRequestId) return;
    finish();
    setVoiceState("Falha na voz neural: " + (error?.message || "erro desconhecido"));
    toast("Voz neural indisponível: " + (error?.message || "erro desconhecido"));
  }
}

function idleVoiceMessage() {
  return voiceEngine?.value === "browser"
    ? "Escuta aprimorada ativa. Diga “Jarvis”."
    : "Escuta local ativa. Diga “Jarvis”.";
}

function finishWakeWindow() {
  if (wakeTimer) clearTimeout(wakeTimer);
  wakeTimer = null;
  wakeArmed = false;
  if (voiceEnabled) setVoiceState(idleVoiceMessage());
}

function acceptVoiceCommand(text) {
  const command = String(text || "").trim();
  if (!command) return;
  if (busy) {
    setVoiceState("Ainda estou processando o comando anterior.");
    return;
  }
  if (wakeTimer) clearTimeout(wakeTimer);
  wakeTimer = null;
  wakeArmed = false;
  voiceReplyPending = true;
  setVoiceState("Comando reconhecido. Enviando ao núcleo…");
  sendMessage(command);
}

function armWakeWord() {
  if (wakeArmed) return;
  wakeArmed = true;
  setVoiceState("Palavra “Jarvis” detectada. Aguardando comando…");
  if (wakeTimer) clearTimeout(wakeTimer);
  wakeTimer = window.setTimeout(finishWakeWindow, 12000);
}

function acknowledgeWake() {
  speakText("À disposição.");
}

function handleRecognizedText(raw) {
  const text = String(raw || "").trim();
  if (!text || voiceSpeaking) return;
  const wake = findWakeWord(text);

  // Se a transcrição final contém somente a palavra de ativação, não a envie
  // ao núcleo como se "Jarvis" fosse o pedido do usuário.
  if (wakeArmed) {
    if (wake) {
      if (wake.command) acceptVoiceCommand(wake.command);
      else acknowledgeWake();
      return;
    }
    acceptVoiceCommand(text);
    return;
  }

  if (!wake) return;
  if (wake.command) {
    acceptVoiceCommand(wake.command);
    return;
  }

  armWakeWord();
  acknowledgeWake();
}

function browserSpeechAvailable() {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function stopBrowserRecognition() {
  if (browserRestartTimer) clearTimeout(browserRestartTimer);
  browserRestartTimer = null;
  if (recognition) {
    recognition.onresult = recognition.onerror = recognition.onend = null;
    try { recognition.abort(); } catch (_) {}
    recognition = null;
  }
}

function scheduleBrowserRestart() {
  if (!voiceEnabled || voiceSpeaking || voiceEngine?.value !== "browser" || browserRestartTimer) return;
  browserRestartTimer = window.setTimeout(() => {
    browserRestartTimer = null;
    if (!voiceEnabled || voiceSpeaking || voiceEngine?.value !== "browser") return;
    try { recognition?.start(); }
    catch (error) {
      if (error?.name !== "InvalidStateError") setVoiceState("Reconectando à escuta aprimorada…");
    }
  }, 450);
}

function startBrowserRecognition() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    throw new Error("Este navegador não oferece reconhecimento aprimorado. Use Chrome ou Edge, ou selecione o modo local.");
  }
  stopBrowserRecognition();
  const instance = new SpeechRecognition();
  recognition = instance;
  instance.lang = "pt-BR";
  instance.continuous = true;
  instance.interimResults = true;
  instance.maxAlternatives = 5;
  instance.onresult = event => {
    for (let index = event.resultIndex; index < event.results.length; index++) {
      const result = event.results[index];
      const alternatives = Array.from(result).map(item => String(item?.transcript || "").trim()).filter(Boolean);
      if (!alternatives.length) continue;
      // Prefere uma hipótese que contenha a palavra de ativação, mesmo que não
      // seja a primeira transcrição escolhida pelo navegador.
      const transcript = alternatives.find(item => findWakeWord(item)) || alternatives[0];
      if (result.isFinal) {
        handleRecognizedText(transcript);
      } else if (!voiceSpeaking) {
        if (!wakeArmed && alternatives.some(item => findWakeWord(item))) {
          armWakeWord();
        } else if (wakeArmed) {
          setVoiceState("Comando: " + transcript);
        } else {
          setVoiceState("Ouvindo… " + transcript);
        }
      }
    }
  };
  instance.onerror = event => {
    const messages = {
      "not-allowed": "Permissão de microfone bloqueada no navegador. Libere o microfone para este endereço.",
      "service-not-allowed": "O serviço de reconhecimento do navegador não está disponível.",
      "audio-capture": "Nenhum microfone foi encontrado.",
      "network": "Falha de rede no reconhecimento aprimorado. Confira a conexão."
    };
    if (event.error === "not-allowed" || event.error === "service-not-allowed") {
      voiceEnabled = false;
      stopBrowserRecognition();
      setVoiceState(messages[event.error], false);
      return;
    }
    if (event.error !== "no-speech" && event.error !== "aborted") {
      setVoiceState(messages[event.error] || ("Falha na escuta: " + event.error));
    }
  };
  instance.onend = () => {
    if (recognition === instance) scheduleBrowserRestart();
  };
  if (voiceDevice) voiceDevice.disabled = true;
  setVoiceState("Conectando ao reconhecimento aprimorado…");
  instance.start();
}

function stopAudioPipeline() {
  stopBrowserRecognition();
  if (processor) {
    processor.onaudioprocess = null;
    try { processor.disconnect(); } catch (_) {}
    processor = null;
  }
  if (audioSource) {
    try { audioSource.disconnect(); } catch (_) {}
    audioSource = null;
  }
  if (silentGain) {
    try { silentGain.disconnect(); } catch (_) {}
    silentGain = null;
  }
  if (recognizer) {
    try { recognizer.remove(); } catch (_) {}
    recognizer = null;
  }
  if (audioContext) {
    try { audioContext.close(); } catch (_) {}
    audioContext = null;
  }
  if (micStream) {
    micStream.getTracks().forEach(track => track.stop());
    micStream = null;
  }
}

async function startAudioPipeline() {
  if (voiceEngine?.value === "browser") {
    startBrowserRecognition();
    return;
  }
  if (voiceDevice) voiceDevice.disabled = false;
  const model = await loadVoiceModel();
  setVoiceState("Abrindo o microfone local…", false);
  const audioConstraints = {
    channelCount: 1,
    echoCancellation: true,
    noiseSuppression: true,
    autoGainControl: true
  };
  if (voiceDevice?.value) audioConstraints.deviceId = { exact: voiceDevice.value };
  micStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints, video: false });
  if (!voiceStarting) {
    stopAudioPipeline();
    return;
  }
  const activeTrack = micStream.getAudioTracks()[0];
  await refreshInputDevices(activeTrack?.getSettings()?.deviceId || "");
  const activeMicLabel = activeTrack?.label || "microfone selecionado";
  audioContext = new AudioContext({ sampleRate: 16000 });
  await audioContext.resume();
  recognizer = new model.KaldiRecognizer(audioContext.sampleRate);
  recognizer.on("result", message => {
    const text = message?.result?.text || "";
    if (text) handleRecognizedText(text);
  });
  recognizer.on("partialresult", message => {
    const partial = message?.result?.partial || "";
    if (!partial || voiceSpeaking) return;
    if (wakeArmed) setVoiceState("Comando: " + partial);
    else if (findWakeWord(partial)) armWakeWord();
    else setVoiceState("Ouvindo… " + partial);
  });
  audioSource = audioContext.createMediaStreamSource(micStream);
  processor = audioContext.createScriptProcessor(4096, 1, 1);
  silentGain = audioContext.createGain();
  silentGain.gain.value = 0;
  processor.onaudioprocess = event => {
    if (!voiceEnabled || voiceSpeaking || !recognizer) {
      if (voiceMeterFill) voiceMeterFill.style.width = "0%";
      return;
    }
    const samples = event.inputBuffer.getChannelData(0);
    let energy = 0;
    for (let i = 0; i < samples.length; i++) energy += samples[i] * samples[i];
    const level = Math.min(100, Math.round(Math.sqrt(energy / samples.length) * 500));
    if (voiceMeterFill) voiceMeterFill.style.width = level + "%";
    try { recognizer.acceptWaveform(event.inputBuffer); }
    catch (error) { setVoiceState("Falha ao processar áudio: " + error.message); }
  };
  audioSource.connect(processor);
  processor.connect(silentGain);
  silentGain.connect(audioContext.destination);
  setVoiceState("Capturando: " + activeMicLabel + " · reconhecimento local.");
}

async function enableVoice() {
  if (voiceStarting || voiceEnabled) return;
  if (!window.isSecureContext) {
    setVoiceState("Acesso ao microfone exige localhost ou HTTPS.", false);
    toast("Abra o JARVIS por http://127.0.0.1:8765.");
    return;
  }
  if (voiceEngine?.value === "local" && !navigator.mediaDevices?.getUserMedia) {
    setVoiceState("O modo local precisa de acesso ao microfone. Use localhost ou HTTPS.", false);
    return;
  }
  if (voiceEngine?.value === "browser" && !browserSpeechAvailable()) {
    setVoiceState("Este navegador não suporta o modo aprimorado. Selecione o modo local.", false);
    return;
  }
  voiceStarting = true;
  voiceToggle.disabled = true;
  try {
    // Unlock Web Audio during the user's click. Later speech responses arrive
    // asynchronously (after network requests) and may otherwise be blocked.
    try { await ensurePlaybackContext().resume(); } catch (_) {}
    await startAudioPipeline();
    if (!voiceStarting) return;
    voiceEnabled = true;
    setVoiceState(voiceEngine?.value === "browser" ? "Escuta aprimorada ativa. Diga “Jarvis”." : "Escuta local ativa. Diga “Jarvis”.");
  } catch (error) {
    voiceEnabled = false;
    stopAudioPipeline();
    const reason = error?.message || error?.name || "erro desconhecido";
    setVoiceState("Não consegui iniciar a escuta: " + reason, false);
    toast("Falha na voz: " + reason);
  } finally {
    voiceStarting = false;
    voiceToggle.disabled = false;
  }
}

function disableVoice() {
  voiceEnabled = false;
  voiceStarting = false;
  if (wakeTimer) clearTimeout(wakeTimer);
  wakeTimer = null;
  wakeArmed = false;
  stopSpeech();
  stopAudioPipeline();
  if (playbackContext) {
    playbackContext.close().catch(() => {});
    playbackContext = null;
  }
  if (voiceDevice) voiceDevice.disabled = voiceEngine?.value === "browser";
  setVoiceState("Escuta desligada. Microfone liberado.", false);
}

voiceEngine?.addEventListener("change", async () => {
  if (!voiceEnabled) {
    if (voiceDevice) voiceDevice.disabled = voiceEngine.value === "browser";
    setVoiceState(voiceEngine.value === "browser"
      ? "Modo aprimorado selecionado · pode usar serviço externo de reconhecimento."
      : "Modo privado selecionado · áudio processado neste dispositivo.", false);
    return;
  }
  voiceEnabled = false;
  voiceStarting = true;
  stopAudioPipeline();
  setVoiceState("Alternando motor de reconhecimento…", false);
  try {
    await startAudioPipeline();
    voiceEnabled = true;
    setVoiceState(voiceEngine.value === "browser"
      ? "Escuta aprimorada ativa. Diga “Jarvis”."
      : "Escuta local ativa. Diga “Jarvis”.");
  } catch (error) {
    voiceEnabled = false;
    stopAudioPipeline();
    setVoiceState("Falha ao trocar o motor: " + (error?.message || error), false);
  } finally {
    voiceStarting = false;
  }
});

voiceToggle.addEventListener("click", () => {
  if (voiceEnabled || voiceStarting) disableVoice();
  else enableVoice();
});

voiceDevice.addEventListener("change", async () => {
  try { localStorage.setItem(VOICE_DEVICE_KEY, voiceDevice.value); } catch (_) {}
  if (!voiceEnabled) return;
  voiceEnabled = false;
  voiceStarting = true;
  stopAudioPipeline();
  setVoiceState("Trocando a entrada de áudio…", false);
  try {
    await startAudioPipeline();
    voiceEnabled = true;
    setVoiceState("Microfone alterado. Escuta local ativa.");
  } catch (error) {
    voiceEnabled = false;
    stopAudioPipeline();
    const reason = error?.message || error?.name || "erro desconhecido";
    setVoiceState("Falha ao abrir esse microfone: " + reason, false);
    toast("Não consegui trocar o microfone: " + reason);
  } finally {
    voiceStarting = false;
  }
});

voiceStop.addEventListener("click", () => {
  stopSpeech();
  if (voiceEnabled) {
    setVoiceState(wakeArmed ? "Pode falar o comando." : idleVoiceMessage());
    if (voiceEngine?.value === "browser") startBrowserRecognition();
  }
});

window.addEventListener("pagehide", () => {
  voiceEnabled = false;
  stopSpeech();
  stopAudioPipeline();
  if (playbackContext) playbackContext.close().catch(() => {});
});
