(() => {
  const chatScroll = document.getElementById("chat");
  const form = document.getElementById("form");
  const input = document.getElementById("q");
  const sendBtn = document.getElementById("send");
  const clearBtn = document.getElementById("clear");
  const themeToggle = document.getElementById("theme-toggle");
  const promptsToggle = document.getElementById("prompts-toggle");
  const quickStrip = document.getElementById("quick-strip");
  const scrollBottomBtn = document.getElementById("scroll-bottom");
  const charCount = document.getElementById("char-count");
  const healthPill = document.getElementById("health-pill");
  const healthText = document.getElementById("health-text");
  const micBtn = document.getElementById("mic");
  const speakToggle = document.getElementById("speak-toggle");
  const toastEl = document.getElementById("toast");
  const DEFAULT_PLACEHOLDER = input.placeholder;
  let micTranscribing = false;
  let autoSpeak = localStorage.getItem("sai_autospeak") === "1";
  let activeListen = null;   // the "Listen" button that is currently speaking

  let isBusy = false;
  let chatInner = null;

  // ---- Session ID ----
  let sessionId = localStorage.getItem("sai_session");
  if (!sessionId) {
    sessionId = "s_" + Math.random().toString(36).slice(2, 10);
    localStorage.setItem("sai_session", sessionId);
  }

  // ---- Theme ----
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("sai_theme", theme);
  }

  const savedTheme = localStorage.getItem("sai_theme");
  const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  applyTheme(savedTheme || (prefersDark ? "dark" : "light"));

  themeToggle.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    applyTheme(current === "dark" ? "light" : "dark");
  });

  // ---- Suggested prompts ----
  const EXAMPLES = [
    {
      cat: "Offices",
      q: "Where does the dean sit?",
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 21h18"/><path d="M5 21V7l7-4 7 4v14"/><path d="M9 21v-4h6v4"/></svg>`,
    },
    {
      cat: "Exams",
      q: "When is my exam?",
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`,
    },
    {
      cat: "Hostel",
      q: "What are the hostel gate timings?",
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>`,
    },
    {
      cat: "Transport",
      q: "Bus timings?",
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/><path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/><circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/></svg>`,
    },
    {
      cat: "Certificates",
      q: "How do I get a bonafide certificate?",
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M9 15h6"/><path d="M9 11h3"/></svg>`,
    },
    {
      cat: "Fees",
      q: "When is the semester tuition fee due?",
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="14" x="2" y="5" rx="2"/><line x1="2" x2="22" y1="10" y2="10"/></svg>`,
    },
  ];

  // Populate quick strip above composer
  EXAMPLES.forEach((item) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "quick-chip";
    btn.textContent = item.q;
    btn.addEventListener("click", () => {
      quickStrip.hidden = true;
      promptsToggle.classList.remove("active");
      ask(item.q);
    });
    quickStrip.appendChild(btn);
  });

  promptsToggle.addEventListener("click", () => {
    const show = quickStrip.hidden;
    quickStrip.hidden = !show;
    promptsToggle.classList.toggle("active", show);
  });

  // ---- Health check ----
  async function checkHealth() {
    try {
      const res = await fetch("/health");
      const data = await res.json();
      if (data.status === "ok" && data.records > 0) {
        healthPill.className = "status-pill online";
        healthText.textContent = `${data.records} facts ready`;
        healthPill.title = `Model: ${data.chat_model} · ${data.records} indexed campus facts`;
      } else if (data.status === "ok") {
        healthPill.className = "status-pill warn";
        healthText.textContent = "0 facts (run ingest)";
        healthPill.title = "No facts indexed yet. Run python ingest.py.";
      } else {
        healthPill.className = "status-pill warn";
        healthText.textContent = "Index needed";
        healthPill.title = data.detail || "Knowledge base unavailable";
      }
    } catch {
      healthPill.className = "status-pill warn";
      healthText.textContent = "Offline";
      healthPill.title = "Cannot reach backend server";
    }
  }
  checkHealth();

  // ---- Safe text / markdown-lite renderer ----
  function appendInlineFormatted(parent, text) {
    // Handles **bold**, `code`, and http(s):// links safely using DOM nodes
    const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`|https?:\/\/[^\s)]+)/g;
    let lastIndex = 0;
    let match;
    while ((match = tokenRegex.exec(text)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
      }
      const token = match[0];
      if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
        const strong = document.createElement("strong");
        strong.textContent = token.slice(2, -2);
        parent.appendChild(strong);
      } else if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
        const code = document.createElement("code");
        code.textContent = token.slice(1, -1);
        parent.appendChild(code);
      } else if (token.startsWith("http://") || token.startsWith("https://")) {
        const a = document.createElement("a");
        a.href = token;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = token;
        parent.appendChild(a);
      } else {
        parent.appendChild(document.createTextNode(token));
      }
      lastIndex = tokenRegex.lastIndex;
    }
    if (lastIndex < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  }

  function renderBotText(container, text) {
    const lines = (text || "").split(/\r?\n/);
    let listEl = null;
    let listTag = null;
    let paraLines = [];

    function flushPara() {
      if (!paraLines.length) return;
      const p = document.createElement("p");
      paraLines.forEach((line, idx) => {
        if (idx > 0) p.appendChild(document.createElement("br"));
        appendInlineFormatted(p, line);
      });
      container.appendChild(p);
      paraLines = [];
    }

    function flushList() {
      if (!listEl) return;
      container.appendChild(listEl);
      listEl = null;
      listTag = null;
    }

    for (const rawLine of lines) {
      const trimmed = rawLine.trim();
      const bulletMatch = trimmed.match(/^[-*•]\s+(.*)$/);
      const numMatch = trimmed.match(/^\d+[.)]\s+(.*)$/);

      if (!trimmed) {
        flushPara();
        flushList();
        continue;
      }

      if (bulletMatch || numMatch) {
        flushPara();
        const tag = bulletMatch ? "ul" : "ol";
        if (listTag !== tag) {
          flushList();
          listEl = document.createElement(tag);
          listTag = tag;
        }
        const li = document.createElement("li");
        appendInlineFormatted(li, (bulletMatch || numMatch)[1]);
        listEl.appendChild(li);
      } else {
        flushList();
        paraLines.push(rawLine);
      }
    }

    flushPara();
    flushList();

    if (!container.hasChildNodes()) {
      container.textContent = text;
    }
  }

  // ---- Chat layout helpers ----
  function ensureChatInner() {
    if (!chatInner) {
      chatScroll.innerHTML = "";
      chatInner = document.createElement("div");
      chatInner.className = "chat-inner";
      chatScroll.appendChild(chatInner);
    }
    return chatInner;
  }

  function clearChatInner() {
    chatInner = null;
    chatScroll.innerHTML = "";
  }

  function scrollToBottom(instant = false) {
    chatScroll.scrollTo({
      top: chatScroll.scrollHeight,
      behavior: instant ? "auto" : "smooth",
    });
  }

  chatScroll.addEventListener("scroll", () => {
    const distanceFromBottom = chatScroll.scrollHeight - chatScroll.scrollTop - chatScroll.clientHeight;
    scrollBottomBtn.hidden = distanceFromBottom < 120;
  });

  scrollBottomBtn.addEventListener("click", () => scrollToBottom(false));

  // ---- Welcome Hero ----
  function renderHero() {
    clearChatInner();
    const hero = document.createElement("section");
    hero.className = "hero";

    hero.innerHTML = `
      <div class="hero-badge">Verified Campus Knowledge</div>
      <h2>How can I help you on campus today?</h2>
      <p class="hero-desc">
        Ask about faculty offices, exam dates, hostel timings, bus routes, fees, or campus procedures.
      </p>
      <div class="prompt-grid" id="hero-grid"></div>
    `;

    chatScroll.appendChild(hero);

    const grid = hero.querySelector("#hero-grid");
    EXAMPLES.forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "prompt-card";
      card.innerHTML = `
        <span class="prompt-icon" aria-hidden="true">${item.icon}</span>
        <span>
          <span class="prompt-cat"></span>
          <span class="prompt-q"></span>
        </span>
      `;
      card.querySelector(".prompt-cat").textContent = item.cat;
      card.querySelector(".prompt-q").textContent = item.q;
      card.addEventListener("click", () => ask(item.q));
      grid.appendChild(card);
    });
  }

  // ---- Message rendering ----
  const BOT_AVATAR_SVG = `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
      <path d="M6 12v5c3 3 9 3 12 0v-5"/>
    </svg>
  `;

  const COPY_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>`;
  const CHECK_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;

  function addUserMessage(text) {
    const inner = ensureChatInner();
    const row = document.createElement("div");
    row.className = "msg-row user";

    const col = document.createElement("div");
    col.className = "msg-col";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;

    col.appendChild(bubble);
    row.appendChild(col);
    inner.appendChild(row);
    scrollToBottom();
    return row;
  }

  function addThinkingMessage() {
    const inner = ensureChatInner();
    const row = document.createElement("div");
    row.className = "msg-row bot";

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = BOT_AVATAR_SVG;

    const col = document.createElement("div");
    col.className = "msg-col";

    const bubble = document.createElement("div");
    bubble.className = "bubble thinking-bubble";
    bubble.innerHTML = `
      <span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>
      <span>Checking verified campus facts…</span>
    `;

    col.appendChild(bubble);
    row.appendChild(avatar);
    row.appendChild(col);
    inner.appendChild(row);
    scrollToBottom();
    return row;
  }

  function addBotMessage(text, options = {}) {
    const { refused = false, sources = [], timing = null, debugFacts = [] } = options;
    const inner = ensureChatInner();

    const row = document.createElement("div");
    row.className = "msg-row bot" + (refused ? " refused" : "");

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = BOT_AVATAR_SVG;

    const col = document.createElement("div");
    col.className = "msg-col";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    renderBotText(bubble, text);
    col.appendChild(bubble);

    const uniqueSources = [...new Set((sources || []).map((s) => s.source).filter(Boolean))];
    const hasFooter = text || uniqueSources.length || timing || (debugFacts && debugFacts.length);

    if (hasFooter) {
      const footer = document.createElement("div");
      footer.className = "msg-footer";

      // Copy button
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "meta-btn";
      copyBtn.innerHTML = `${COPY_SVG}<span>Copy</span>`;
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(text);
          copyBtn.classList.add("copied");
          copyBtn.innerHTML = `${CHECK_SVG}<span>Copied</span>`;
          setTimeout(() => {
            copyBtn.classList.remove("copied");
            copyBtn.innerHTML = `${COPY_SVG}<span>Copy</span>`;
          }, 1600);
        } catch {
          // Clipboard fallback ignored
        }
      });
      footer.appendChild(copyBtn);

      // Listen button (text to speech)
      const listenBtn = document.createElement("button");
      listenBtn.type = "button";
      listenBtn.className = "meta-btn listen-btn";
      listenBtn.innerHTML = `${SPEAKER_SVG}<span>Listen</span>`;
      listenBtn.addEventListener("click", () => toggleListen(listenBtn, text));
      footer.appendChild(listenBtn);

      if (!refused && uniqueSources.length) {
        uniqueSources.forEach((src) => {
          const pill = document.createElement("span");
          pill.className = "meta-pill";
          pill.textContent = src;
          footer.appendChild(pill);
        });
      }

      if (timing && typeof timing.total_s === "number") {
        const timePill = document.createElement("span");
        timePill.className = "meta-pill time";
        timePill.textContent = `${timing.total_s}s`;
        timePill.title = `Retrieve: ${timing.retrieve_s}s · Generate: ${timing.generate_s}s`;
        footer.appendChild(timePill);
      }

      if (debugFacts && debugFacts.length) {
        const factsBtn = document.createElement("button");
        factsBtn.type = "button";
        factsBtn.className = "meta-btn";
        factsBtn.textContent = `Facts (${debugFacts.length})`;

        const drawer = document.createElement("div");
        drawer.className = "facts-drawer";
        drawer.hidden = true;

        debugFacts.forEach((f) => {
          const item = document.createElement("div");
          item.className = "fact-item";

          const head = document.createElement("div");
          head.className = "fact-head";

          const idSpan = document.createElement("span");
          idSpan.textContent = `${f.id}${f.source ? " · " + f.source : ""}`;

          const scoreSpan = document.createElement("span");
          scoreSpan.className = "fact-badge";
          scoreSpan.textContent = f.keyword ? `kw · d=${f.distance}` : `d=${f.distance}`;

          head.appendChild(idSpan);
          head.appendChild(scoreSpan);

          const body = document.createElement("div");
          body.className = "fact-text";
          body.textContent = f.text;

          item.appendChild(head);
          item.appendChild(body);
          drawer.appendChild(item);
        });

        factsBtn.addEventListener("click", () => {
          drawer.hidden = !drawer.hidden;
          factsBtn.textContent = drawer.hidden
            ? `Facts (${debugFacts.length})`
            : `Hide facts`;
        });

        footer.appendChild(factsBtn);
        col.appendChild(footer);
        col.appendChild(drawer);
      } else {
        col.appendChild(footer);
      }
    }

    row.appendChild(avatar);
    row.appendChild(col);
    inner.appendChild(row);
    scrollToBottom();
    return row;
  }

  // ---- Input behavior ----
  function updateComposerState() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 140) + "px";

    const len = input.value.length;
    if (len >= 350) {
      charCount.hidden = false;
      charCount.textContent = `${len}/500`;
      charCount.classList.toggle("near-limit", len >= 450);
    } else {
      charCount.hidden = true;
    }

    sendBtn.disabled = isBusy || !input.value.trim();
    if (micBtn) micBtn.disabled = isBusy || micTranscribing;
  }

  input.addEventListener("input", updateComposerState);

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      const text = input.value.trim();
      if (!text || isBusy) return;
      input.value = "";
      updateComposerState();
      ask(text);
    }
  });

  // ---- Ask API ----
  async function ask(text, opts = {}) {
    const question = (text || "").trim();
    if (!question || isBusy) return;

    isBusy = true;
    updateComposerState();

    resetSpeech();
    addUserMessage(question);
    const thinkingRow = addThinkingMessage();

    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          message: question,
        }),
      });

      if (!res.ok) {
        let detail = res.statusText;
        try {
          const errBody = await res.json();
          detail = errBody.detail || detail;
        } catch {
          // keep statusText
        }
        throw new Error(detail);
      }

      const data = await res.json();
      thinkingRow.remove();

      const botRow = addBotMessage(data.answer, {
        refused: Boolean(data.refused),
        sources: data.sources || [],
        timing: data.timing || null,
        debugFacts: data.debug_facts || [],
      });

      // spoken reply: after a voice question, or when "read answers aloud" is on
      if (opts.speak || autoSpeak) {
        const lb = botRow.querySelector(".listen-btn");
        if (lb) lb.click();
      }
    } catch (err) {
      thinkingRow.remove();
      addBotMessage("Something went wrong: " + err.message, { refused: true });
    } finally {
      isBusy = false;
      updateComposerState();
      input.focus();
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || isBusy) return;
    input.value = "";
    updateComposerState();
    ask(text);
  });

  clearBtn.addEventListener("click", async () => {
    if (isBusy) return;
    resetSpeech();
    try {
      await fetch("/clear/" + encodeURIComponent(sessionId), { method: "POST" });
    } catch {
      // still reset UI
    }
    renderHero();
    input.focus();
  });

  // ---- Voice (speech to text, text to speech) ----
  const SPEAKER_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>`;
  const STOP_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>`;

  let toastTimer = null;
  function showToast(message) {
    toastEl.textContent = message;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 5000);
  }

  function resetListenBtn(btn) {
    btn.classList.remove("playing", "loading");
    btn.innerHTML = `${SPEAKER_SVG}<span>Listen</span>`;
  }

  function resetSpeech() {
    if (typeof SaiVoice !== "undefined") SaiVoice.stopSpeaking();
    if (activeListen) resetListenBtn(activeListen);
    activeListen = null;
  }

  async function toggleListen(btn, text) {
    if (typeof SaiVoice === "undefined") return;
    if (activeListen === btn) { resetSpeech(); return; }     // second click = stop
    resetSpeech();
    activeListen = btn;
    btn.classList.add("loading");
    btn.innerHTML = `${SPEAKER_SVG}<span>Loading…</span>`;
    try {
      await SaiVoice.speak(text, () => {
        if (activeListen === btn) { resetListenBtn(btn); activeListen = null; }
      });
      if (activeListen === btn) {
        btn.classList.remove("loading");
        btn.classList.add("playing");
        btn.innerHTML = `${STOP_SVG}<span>Stop</span>`;
      }
    } catch (e) {
      if (activeListen === btn) { resetListenBtn(btn); activeListen = null; }
      showToast("Could not play speech: " + e.message);
    }
  }

  function setAutoSpeakUI() {
    speakToggle.classList.toggle("active", autoSpeak);
    speakToggle.setAttribute("aria-pressed", String(autoSpeak));
    speakToggle.title = "Read answers aloud: " + (autoSpeak ? "on" : "off");
  }

  speakToggle.addEventListener("click", () => {
    autoSpeak = !autoSpeak;
    localStorage.setItem("sai_autospeak", autoSpeak ? "1" : "0");
    setAutoSpeakUI();
    if (!autoSpeak) resetSpeech();
  });

  async function toggleMic() {
    if (isBusy || micTranscribing) return;

    if (!SaiVoice.isRecording) {
      resetSpeech();
      try {
        await SaiVoice.startRecording();
        micBtn.classList.add("recording");
        micBtn.title = "Tap to stop and send";
        input.placeholder = "Listening… tap the microphone again to send";
      } catch (e) {
        showToast(e.message);
      }
      return;
    }

    // stop recording -> transcribe -> ask
    micBtn.classList.remove("recording");
    micTranscribing = true;
    micBtn.classList.add("busy");
    input.placeholder = "Transcribing…";
    updateComposerState();
    try {
      const text = await SaiVoice.stopRecording();
      if (!text) {
        showToast("I couldn't hear anything. Try again, a bit closer to the microphone.");
      } else {
        ask(text, { speak: true });          // not awaited: the mic resets right away
      }
    } catch (e) {
      showToast("Voice input failed: " + e.message);
    } finally {
      micTranscribing = false;
      micBtn.classList.remove("busy");
      micBtn.title = "Speak your question";
      input.placeholder = DEFAULT_PLACEHOLDER;
      updateComposerState();
    }
  }

  micBtn.addEventListener("click", toggleMic);

  setAutoSpeakUI();
  if (typeof SaiVoice !== "undefined") {
    SaiVoice.status().then((s) => {
      micBtn.hidden = !s.stt;                                            // needs faster-whisper on the server
      speakToggle.hidden = !(s.tts || "speechSynthesis" in window);      // Piper, or the browser's own voice
    });
  }

  // ---- Initial Load ----
  updateComposerState();

  fetch("/history/" + encodeURIComponent(sessionId))
    .then((r) => {
      if (!r.ok) throw new Error("History unavailable");
      return r.json();
    })
    .then((history) => {
      if (!Array.isArray(history) || !history.length) {
        renderHero();
        return;
      }
      history.forEach((m) => {
        if (m.role === "user") {
          addUserMessage(m.content);
        } else {
          const isRefusal =
            typeof m.content === "string" &&
            m.content.includes("don't have that information in my verified data");
          addBotMessage(m.content, { refused: isRefusal });
        }
      });
      scrollToBottom(true);
    })
    .catch(() => {
      renderHero();
    });
})();
