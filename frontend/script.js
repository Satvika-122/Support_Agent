(function () {
  const STORAGE_KEY = "trendly_support_chat";
  const SESSION_KEY = "trendly_support_session_id";
  const STOPPED_KEY = "trendly_support_stopped";
  const WELCOME_MESSAGE = "Hi, welcome to Trendly Support Agent";

  const messagesEl = document.getElementById("messages");
  const formEl = document.getElementById("chatForm");
  const inputEl = document.getElementById("messageInput");
  const sendButtonEl = document.getElementById("sendButton");
  const typingEl = document.getElementById("typingIndicator");
  const clearButtonEl = document.getElementById("clearChat");

  const sessionId = getOrCreateSessionId();
  let messages = loadMessages();
  let stopped = sessionStorage.getItem(STOPPED_KEY) === "true";
  let sending = false;

  if (messages.length === 0) {
    messages = [{ role: "assistant", content: WELCOME_MESSAGE }];
    persistMessages();
  }
  renderMessages();
  setStopped(stopped);

  formEl.addEventListener("submit", async function (event) {
    event.preventDefault();
    await sendMessage();
  });

  inputEl.addEventListener("keydown", async function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      await sendMessage();
    }
  });

  inputEl.addEventListener("input", function () {
    inputEl.style.height = "auto";
    inputEl.style.height = `${Math.min(inputEl.scrollHeight, 132)}px`;
  });

  clearButtonEl.addEventListener("click", function () {
    messages = [{ role: "assistant", content: WELCOME_MESSAGE }];
    stopped = false;
    sessionStorage.removeItem(STORAGE_KEY);
    sessionStorage.removeItem(STOPPED_KEY);
    persistMessages();
    renderMessages();
    setStopped(false);
    inputEl.focus();
  });

  async function sendMessage() {
    const text = inputEl.value.trim();
    if (!text || sending) {
      return;
    }

    appendMessage("user", text);
    inputEl.value = "";
    inputEl.style.height = "auto";

    if (text.toLowerCase() === "stop") {
      stopped = true;
      sessionStorage.setItem(STOPPED_KEY, "true");
      appendMessage("assistant", "Chat stopped.");
      setStopped(true);
      return;
    }

    sending = true;
    setLoading(true);

    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          session_id: sessionId,
          message: text,
        }),
      });

      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.detail || "Request failed");
      }
      appendMessage("assistant", payload.response);
    } catch (error) {
      appendMessage("error", "The support agent is unavailable right now. Please try again.");
    } finally {
      sending = false;
      setLoading(false);
      inputEl.focus();
    }
  }

  function appendMessage(role, content) {
    messages.push({ role, content });
    persistMessages();
    renderMessages();
  }

  function persistMessages() {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
  }

  function renderMessages() {
    messagesEl.innerHTML = "";
    for (const message of messages) {
      const bubble = document.createElement("article");
      bubble.className = `message ${message.role}`;
      bubble.textContent = message.content;
      messagesEl.appendChild(bubble);
    }
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function setLoading(value) {
    formEl.classList.toggle("loading", value);
    typingEl.hidden = !value;
    inputEl.disabled = value || stopped;
    sendButtonEl.disabled = value || stopped;
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function setStopped(value) {
    inputEl.disabled = value;
    sendButtonEl.disabled = value;
    inputEl.placeholder = value ? "Chat stopped. Clear to start again." : "Ask about an order or policy";
  }

  function loadMessages() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (_error) {
      return [];
    }
  }

  function getOrCreateSessionId() {
    const existing = sessionStorage.getItem(SESSION_KEY);
    if (existing) {
      return existing;
    }
    const created = `web-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    sessionStorage.setItem(SESSION_KEY, created);
    return created;
  }
})();
