(() => {
  const params = new URLSearchParams(location.search);
  const token = params.get("token") || sessionStorage.getItem("wincua_chat_token") || "";
  if (token) sessionStorage.setItem("wincua_chat_token", token);

  const headers = () => ({
    "Content-Type": "application/json",
    ...(token ? { "X-Wincua-Token": token } : {}),
  });

  const messagesEl = document.getElementById("messages");
  const form = document.getElementById("compose");
  const input = document.getElementById("input");
  const sendBtn = document.getElementById("send");
  const busy = document.getElementById("busy");
  const statusPill = document.getElementById("status-pill");
  const metaEl = document.getElementById("session-meta");
  const hitlLink = document.getElementById("hitl-link");

  function appendMsg(m) {
    const div = document.createElement("div");
    div.className = `msg ${m.role}`;
    const tag = document.createElement("div");
    tag.className = "tag";
    tag.textContent = m.role === "tool" ? `tool · ${(m.meta && m.meta.tool) || ""}` : m.role;
    div.appendChild(tag);
    const body = document.createElement("div");
    body.textContent = m.content || "";
    div.appendChild(body);
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function refreshMeta() {
    const res = await fetch("/api/state", { headers: headers() });
    if (!res.ok) {
      statusPill.textContent = res.status === 401 ? "token required — reload with ?token=…" : `error ${res.status}`;
      return;
    }
    const data = await res.json();
    statusPill.textContent = data.provider || "ready";
    statusPill.classList.add("ok");
    metaEl.innerHTML = "";
    for (const [k, v] of Object.entries(data)) {
      if (k === "messages") continue;
      const dt = document.createElement("dt");
      dt.textContent = k;
      const dd = document.createElement("dd");
      dd.textContent = typeof v === "string" ? v : JSON.stringify(v);
      metaEl.appendChild(dt);
      metaEl.appendChild(dd);
    }
    if (data.hitl_url) {
      hitlLink.href = data.hitl_url;
      hitlLink.textContent = data.hitl_url;
    }
    (data.messages || []).forEach(appendMsg);
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    appendMsg({ role: "user", content: text });
    input.value = "";
    sendBtn.disabled = true;
    busy.hidden = false;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: headers(),
        body: JSON.stringify({ message: text }),
      });
      const data = await res.json();
      if (!res.ok) {
        appendMsg({ role: "assistant", content: data.error || "request failed" });
        return;
      }
      (data.new_messages || []).forEach(appendMsg);
    } catch (err) {
      appendMsg({ role: "assistant", content: String(err) });
    } finally {
      sendBtn.disabled = false;
      busy.hidden = true;
    }
  });

  refreshMeta().catch((err) => {
    statusPill.textContent = String(err);
  });
})();