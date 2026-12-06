/**
 * Browser-only Interview Question Speech Synthesis
 * Uses window.speechSynthesis exclusively — no audio data is ever sent to any server.
 * Remembers speed setting for the session via sessionStorage.
 */
(function () {
  const SESSION_SPEED_KEY = "interviewSpeechRate";
  const SESSION_VOICE_KEY = "interviewSpeechVoice";

  function isSpeechSupported() {
    return (
      typeof window !== "undefined" &&
      "speechSynthesis" in window &&
      typeof window.SpeechSynthesisUtterance === "function"
    );
  }

  function getSavedSpeed() {
    try {
      const raw = sessionStorage.getItem(SESSION_SPEED_KEY);
      const parsed = parseFloat(raw || "1");
      return Number.isFinite(parsed) && parsed >= 0.5 && parsed <= 2.0 ? parsed : 1.0;
    } catch {
      return 1.0;
    }
  }

  function saveSpeed(rate) {
    try {
      sessionStorage.setItem(SESSION_SPEED_KEY, String(rate));
    } catch {
      // Ignore sessionStorage restrictions
    }
  }

  function getSavedVoiceName() {
    try {
      return sessionStorage.getItem(SESSION_VOICE_KEY) || "";
    } catch {
      return "";
    }
  }

  function saveVoiceName(name) {
    try {
      sessionStorage.setItem(SESSION_VOICE_KEY, name || "");
    } catch {
      // Ignore sessionStorage restrictions
    }
  }

  function initQuestionSpeech() {
    const listenButtons = document.querySelectorAll(".btn-listen-question");
    const controlsBars = document.querySelectorAll(".speech-controls-bar");
    const unavailableNotes = document.querySelectorAll(".speech-unavailable-note");

    if (!isSpeechSupported()) {
      listenButtons.forEach((btn) => btn.classList.add("d-none"));
      controlsBars.forEach((bar) => bar.classList.add("d-none"));
      unavailableNotes.forEach((note) => note.classList.remove("d-none"));
      return;
    }

    const synth = window.speechSynthesis;
    const rateSelects = document.querySelectorAll(".speech-rate-select");
    const voiceSelects = document.querySelectorAll(".speech-voice-select");
    const stopButtons = document.querySelectorAll(".btn-stop-question-speech");

    const savedRate = getSavedSpeed();
    rateSelects.forEach((sel) => {
      sel.value = String(savedRate);
      sel.addEventListener("change", () => {
        const nextRate = parseFloat(sel.value) || 1.0;
        saveSpeed(nextRate);
        rateSelects.forEach((other) => {
          other.value = String(nextRate);
        });
      });
    });

    function populateVoices() {
      const voices = synth.getVoices ? synth.getVoices() : [];
      const savedVoice = getSavedVoiceName();
      voiceSelects.forEach((sel) => {
        const currentVal = sel.value || savedVoice;
        sel.innerHTML = "";
        const defaultOpt = document.createElement("option");
        defaultOpt.value = "";
        defaultOpt.textContent = "Default Voice";
        sel.appendChild(defaultOpt);

        voices.forEach((v) => {
          const opt = document.createElement("option");
          opt.value = v.name;
          opt.textContent = `${v.name} (${v.lang})`;
          if (v.name === currentVal) {
            opt.selected = true;
          }
          sel.appendChild(opt);
        });
      });
    }

    populateVoices();
    if (typeof synth.onvoiceschanged !== "undefined") {
      synth.addEventListener("voiceschanged", populateVoices);
    }

    voiceSelects.forEach((sel) => {
      sel.addEventListener("change", () => {
        saveVoiceName(sel.value);
        voiceSelects.forEach((other) => {
          other.value = sel.value;
        });
      });
    });

    function stopSpeaking() {
      synth.cancel();
      document.querySelectorAll(".btn-listen-question.is-speaking").forEach((b) => {
        b.classList.remove("is-speaking");
        b.setAttribute("aria-pressed", "false");
      });
    }

    stopButtons.forEach((btn) => {
      btn.addEventListener("click", stopSpeaking);
    });

    document.addEventListener("click", (e) => {
      const btn = e.target.closest(".btn-listen-question");
      if (!btn) return;
      if (!isSpeechSupported()) return;

      let text = (btn.getAttribute("data-question-text") || "").trim();
      const targetId = btn.getAttribute("data-question-target");
      if (!text && targetId) {
        const targetEl = document.getElementById(targetId);
        if (targetEl) text = (targetEl.textContent || "").trim();
      }
      if (!text) return;

      stopSpeaking();

      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = getSavedSpeed();

      const selectedVoiceName = getSavedVoiceName();
      if (selectedVoiceName && synth.getVoices) {
        const match = synth.getVoices().find((v) => v.name === selectedVoiceName);
        if (match) utterance.voice = match;
      }

      btn.classList.add("is-speaking");
      btn.setAttribute("aria-pressed", "true");
      utterance.onend = () => {
        btn.classList.remove("is-speaking");
        btn.setAttribute("aria-pressed", "false");
      };
      utterance.onerror = () => {
        btn.classList.remove("is-speaking");
        btn.setAttribute("aria-pressed", "false");
      };

      synth.speak(utterance);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initQuestionSpeech);
  } else {
    initQuestionSpeech();
  }
})();
