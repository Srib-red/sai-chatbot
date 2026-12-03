/* Sai Assist voice helper. Works with any page; no framework needed.

   SaiVoice.status()            -> {stt, tts, ...}  what the server can do
   SaiVoice.startRecording()    -> asks for the microphone and starts recording
   SaiVoice.stopRecording()     -> stops, sends audio to /stt, resolves with the text
   SaiVoice.cancelRecording()   -> stops and throws the recording away
   SaiVoice.speak(text, onEnd)  -> speaks the text (Piper via /tts, else the browser's own voice);
                                   resolves when playback starts, calls onEnd() when it finishes
   SaiVoice.stopSpeaking()      -> silences any speech
   SaiVoice.isRecording / SaiVoice.isSpeaking

   The microphone only works on http://127.0.0.1, http://localhost or https:// pages. */
const SaiVoice = (() => {
  let recorder = null, stream = null, chunks = [], audio = null, recording = false, speaking = false;

  async function status() {
    try {
      const r = await fetch("/voice/status");
      return r.ok ? await r.json() : { stt: false, tts: false };
    } catch { return { stt: false, tts: false }; }
  }

  function pickMime() {
    for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]) {
      if (window.MediaRecorder && MediaRecorder.isTypeSupported(m)) return m;
    }
    return "";
  }

  function releaseMic() {
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null;
  }

  async function startRecording() {
    if (recording) return;
    if (!navigator.mediaDevices || !window.MediaRecorder) {
      throw new Error("This browser cannot record audio. Use Chrome or Edge on http://127.0.0.1:8000");
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      throw new Error("Microphone blocked. Click the lock icon in the address bar and allow the microphone.");
    }
    const mime = pickMime();
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : {});
    chunks = [];
    recorder.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
    recorder.start();
    recording = true;
  }

  function cancelRecording() {
    if (recorder && recorder.state !== "inactive") { recorder.onstop = null; recorder.stop(); }
    releaseMic(); recording = false; chunks = [];
  }

  function stopRecording() {
    return new Promise((resolve, reject) => {
      if (!recording || !recorder) return reject(new Error("Not recording"));
      recorder.onstop = async () => {
        releaseMic(); recording = false;
        const type = recorder.mimeType || "audio/webm";
        const blob = new Blob(chunks, { type });
        chunks = [];
        if (blob.size < 1000) return reject(new Error("Recording was empty. Hold the button a bit longer."));
        const ext = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "mp4" : "webm";
        const fd = new FormData();
        fd.append("file", blob, "speech." + ext);
        try {
          const r = await fetch("/stt", { method: "POST", body: fd });
          const data = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(data.detail || r.statusText);
          resolve((data.text || "").trim());
        } catch (e) { reject(e); }
      };
      recorder.stop();
    });
  }

  // Remove things that sound bad when read aloud (used only for the browser-voice fallback;
  // the server does the same cleaning for Piper).
  function cleanForSpeech(t) {
    return t.replace(/\((?=[^)]*\d)[A-Z0-9 /]{3,}\)/g, "")
            .replace(/^\s*[-•*]\s*/gm, "").replace(/[*_`#>]/g, "")
            .replace(/&/g, " and ").replace(/;/g, ".").replace(/\n/g, ". ")
            .replace(/\s+/g, " ").slice(0, 700).trim();
  }

  function stopSpeaking() {
    if (audio) { audio.pause(); audio = null; }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    speaking = false;
  }

  async function speak(text, onEnd) {
    stopSpeaking();
    speaking = true;
    try {
      const r = await fetch("/tts", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!r.ok) throw new Error("tts unavailable");
      const url = URL.createObjectURL(await r.blob());
      audio = new Audio(url);
      audio.onended = () => { speaking = false; URL.revokeObjectURL(url); if (onEnd) onEnd(); };
      await audio.play();
    } catch {
      // Piper not installed or failed: use the browser's built-in voice instead
      if (!("speechSynthesis" in window)) { speaking = false; throw new Error("No text-to-speech available"); }
      const u = new SpeechSynthesisUtterance(cleanForSpeech(text));
      u.lang = "en-IN";
      u.onend = () => { speaking = false; if (onEnd) onEnd(); };
      speechSynthesis.speak(u);
    }
  }

  return {
    status, startRecording, stopRecording, cancelRecording, speak, stopSpeaking,
    get isRecording() { return recording; }, get isSpeaking() { return speaking; },
  };
})();
