// HINA Autonomous Chat Application Script
document.addEventListener("DOMContentLoaded", () => {
  const chatMessages = document.getElementById("chat-messages");
  const chatForm = document.getElementById("chat-form");
  const userInput = document.getElementById("user-input");
  const clearChatBtn = document.getElementById("clear-chat-btn");
  const newChatBtn = document.getElementById("new-chat-btn");
  const modelSelect = document.getElementById("model-select");

  // Auto-resize textarea
  userInput.addEventListener("input", () => {
    userInput.style.height = "auto";
    userInput.style.height = Math.min(userInput.scrollHeight, 120) + "px";
  });

  // Handle send message
  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = userInput.value.trim();
    if (!text) return;

    // Append user message
    appendMessage("user", text);
    userInput.value = "";
    userInput.style.height = "auto";

    // Simulate agent reaction & streaming response
    simulateAgentReply(text);
  });

  // Enter to send (Shift+Enter for newline)
  userInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      chatForm.dispatchEvent(new Event("submit"));
    }
  });

  clearChatBtn.addEventListener("click", () => {
    chatMessages.innerHTML = "";
    appendMessage("assistant", "Chat history cleared. How can I assist you with your project today?");
  });

  newChatBtn.addEventListener("click", () => {
    chatMessages.innerHTML = "";
    appendMessage("assistant", "New conversation started. Ready for your instructions!");
  });

  function appendMessage(role, text) {
    const msgDiv = document.createElement("div");
    msgDiv.className = `message ${role}-message`;

    const avatarDiv = document.createElement("div");
    avatarDiv.className = "avatar";
    avatarDiv.textContent = role === "assistant" ? "H" : "U";

    const contentDiv = document.createElement("div");
    contentDiv.className = "message-content";

    const p = document.createElement("p");
    p.textContent = text;
    contentDiv.appendChild(p);

    msgDiv.appendChild(avatarDiv);
    msgDiv.appendChild(contentDiv);
    chatMessages.appendChild(msgDiv);

    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function simulateAgentReply(userText) {
    const model = modelSelect.value;
    const msgDiv = document.createElement("div");
    msgDiv.className = "message assistant-message";

    const avatarDiv = document.createElement("div");
    avatarDiv.className = "avatar";
    avatarDiv.textContent = "H";

    const contentDiv = document.createElement("div");
    contentDiv.className = "message-content";

    const p = document.createElement("p");
    p.textContent = "Thinking...";
    contentDiv.appendChild(p);

    const pill = document.createElement("div");
    pill.className = "pill-tag";
    pill.textContent = `Model: ${model}`;
    contentDiv.appendChild(pill);

    msgDiv.appendChild(avatarDiv);
    msgDiv.appendChild(contentDiv);
    chatMessages.appendChild(msgDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    setTimeout(() => {
      p.textContent = `I received your command: "${userText}". The local application is operating smoothly on this port!`;
      chatMessages.scrollTop = chatMessages.scrollHeight;
    }, 450);
  }
});
