/* ==========================================================================
   LOST & FOUND AI - Frontend Interactions, Theme Toggle, Upload Preview & Chatbot
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle();
  initImageUploadPreview();
  initAiLoadingForms();
  initChatbotWidget();
  initLocationChips();
});

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

/* 1. Light & Dark Mode Toggle */
function initThemeToggle() {
  const html = document.documentElement;
  const toggleBtn = document.getElementById("themeToggleBtn");
  const savedTheme = localStorage.getItem("lf_theme") || "light";
  applyTheme(savedTheme);

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
      localStorage.setItem("lf_theme", next);
    });
  }

  function applyTheme(theme) {
    html.setAttribute("data-theme", theme);
    if (!toggleBtn) return;
    const icon = toggleBtn.querySelector("i");
    if (icon) {
      icon.className = theme === "dark" ? "fa-solid fa-sun text-warning" : "fa-solid fa-moon";
    }
    toggleBtn.setAttribute(
      "title",
      theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"
    );
  }
}

/* 2. Drag & Drop Image Upload Preview & Validation */
function initImageUploadPreview() {
  const dropzone = document.getElementById("imageDropzone");
  const fileInput = document.getElementById("imageInput");
  const previewWrap = document.getElementById("imagePreviewWrap");
  const previewImg = document.getElementById("imagePreview");
  const fileNameLabel = document.getElementById("imageFileName");

  if (!dropzone || !fileInput) return;

  dropzone.addEventListener("click", () => fileInput.click());

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });

  dropzone.addEventListener("dragleave", () => {
    dropzone.classList.remove("dragover");
  });

  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      fileInput.files = e.dataTransfer.files;
      handleFilePreview(e.dataTransfer.files[0]);
    }
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files.length > 0) {
      handleFilePreview(fileInput.files[0]);
    }
  });

  function handleFilePreview(file) {
    const allowed = ["image/png", "image/jpeg", "image/webp"];
    if (!allowed.includes(file.type)) {
      alert("Unsupported image format. Please choose PNG, JPG, JPEG, or WEBP.");
      fileInput.value = "";
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      alert("Image exceeds 5 MB size limit. Please choose a smaller photograph.");
      fileInput.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      if (previewImg) previewImg.src = ev.target.result;
      if (fileNameLabel) fileNameLabel.textContent = `${file.name} (${(file.size / 1024).toFixed(0)} KB)`;
      if (previewWrap) previewWrap.classList.remove("d-none");
    };
    reader.readAsDataURL(file);
  }
}

/* 3. Campus Location Quick-Select Chips */
function initLocationChips() {
  const chips = document.querySelectorAll(".location-chip");
  const locInput = document.getElementById("locationInput");
  if (!chips.length || !locInput) return;

  chips.forEach((chip) => {
    chip.addEventListener("click", () => {
      locInput.value = chip.getAttribute("data-location") || chip.textContent.trim();
      chips.forEach((c) => c.classList.remove("active", "btn-info", "text-white"));
      chip.classList.add("active", "btn-info", "text-white");
    });
  });
}

/* 4. AI Processing Loading Overlay on Report Submit or Re-Scan */
function initAiLoadingForms() {
  const overlay = document.getElementById("aiLoadingOverlay");
  if (!overlay) return;

  document.querySelectorAll("form[data-ai-loading='true']").forEach((form) => {
    form.addEventListener("submit", () => {
      overlay.classList.add("active");
    });
  });
}

/* 5. Interactive Rule-Based + Live Search AI Chatbot */
function initChatbotWidget() {
  const fab = document.getElementById("chatbotFab");
  const panel = document.getElementById("chatbotPanel");
  const closeBtn = document.getElementById("chatbotCloseBtn");
  const form = document.getElementById("chatbotForm");
  const input = document.getElementById("chatbotInput");
  const messagesBox = document.getElementById("chatbotMessages");

  if (!fab || !panel || !form || !input || !messagesBox) return;

  fab.addEventListener("click", () => {
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) {
      input.focus();
    }
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", () => panel.classList.remove("open"));
  }

  document.querySelectorAll(".chatbot-quick-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const prompt = btn.getAttribute("data-prompt");
      if (prompt) sendChatMessage(prompt);
    });
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    sendChatMessage(text);
  });

  async function sendChatMessage(text) {
    appendBubble(text, "user");
    const typingEl = appendBubble("Thinking...", "bot");

    try {
      const res = await fetch("/api/chatbot", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify({ message: text }),
      });
      const data = await res.json();
      typingEl.remove();
      appendBotReply(data.reply || "How can I assist you?", data.links || []);
    } catch (_err) {
      typingEl.textContent = "Unable to reach assistant right now. Please try again.";
    }
  }

  function appendBubble(text, sender) {
    const div = document.createElement("div");
    div.className = `chat-bubble ${sender === "user" ? "chat-bubble-user" : "chat-bubble-bot"}`;
    div.textContent = text;
    messagesBox.appendChild(div);
    messagesBox.scrollTop = messagesBox.scrollHeight;
    return div;
  }

  function appendBotReply(text, links) {
    const div = document.createElement("div");
    div.className = "chat-bubble chat-bubble-bot";
    const p = document.createElement("div");
    p.textContent = text;
    div.appendChild(p);

    if (Array.isArray(links) && links.length > 0) {
      const linkWrap = document.createElement("div");
      linkWrap.className = "d-flex flex-wrap gap-1 mt-2";
      links.forEach((lnk) => {
        const a = document.createElement("a");
        a.href = lnk.url;
        a.className = "btn btn-sm btn-outline-primary rounded-pill py-0 px-2";
        a.style.fontSize = "0.78rem";
        a.textContent = lnk.label;
        linkWrap.appendChild(a);
      });
      div.appendChild(linkWrap);
    }

    messagesBox.appendChild(div);
    messagesBox.scrollTop = messagesBox.scrollHeight;
  }
}

/* Helper for Login Demo Fill Buttons */
function fillDemoLogin(email, password) {
  const emailInput = document.getElementById("loginEmail");
  const pwInput = document.getElementById("loginPassword");
  if (emailInput && pwInput) {
    emailInput.value = email;
    pwInput.value = password;
  }
}
