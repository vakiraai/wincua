(() => {
  const params = new URLSearchParams(location.search);
  const token = params.get("token") || sessionStorage.getItem("wincua_chat_token") || "";
  if (token) sessionStorage.setItem("wincua_chat_token", token);

  const apiBase = () => {
    const u = new URL(location.origin);
    const tok = token ? `token=${encodeURIComponent(token)}` : "";
    return { origin: u.origin, qs: tok };
  };

  const headers = () => ({
    "Content-Type": "application/json",
    ...(token ? { "X-Wincua-Token": token } : {}),
  });

  const fetchJson = async (path, init) => {
    const { origin, qs } = apiBase();
    const sep = path.includes("?") ? "&" : "?";
    const url = qs ? `${origin}${path}${sep}${qs}` : `${origin}${path}`;
    const res = await fetch(url, { ...init, headers: { ...headers(), ...(init && init.headers) } });
    let data = {};
    try {
      data = await res.json();
    } catch (_) {
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} (non-JSON response — server may have restarted)`);
      }
    }
    return { res, data };
  };

  const messagesEl = document.getElementById("messages");
  const form = document.getElementById("compose");
  const input = document.getElementById("input");
  const sendBtn = document.getElementById("send");
  const busy = document.getElementById("busy");
  const busyDetail = document.getElementById("busy-detail");
  const statusPill = document.getElementById("status-pill");
  const metaEl = document.getElementById("session-meta");
  const hitlLink = document.getElementById("hitl-link");

  let renderedCount = 0;

  function appendMsg(m) {
    if (m.role === "user" && renderedCount === 0) {
      /* state hydrate may include past user msgs */
    }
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
    renderedCount += 1;
  }

  function appendSlice(messages, skip) {
    const slice = (messages || []).slice(skip);
    slice.forEach(appendMsg);
    return (messages || []).length;
  }

  async function refreshMeta() {
    const { res, data } = await fetchJson("/api/state", { method: "GET" });
    if (!res.ok) {
      statusPill.textContent = res.status === 401 ? "token required — reload with ?token=…" : `error ${res.status}`;
      return;
    }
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
    renderedCount = appendSlice(data.messages, renderedCount);
  }

  function fetchFailedHint(err) {
    const msg = String(err);
    if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
      return (
        `${msg}\n\nThe browser lost contact with wincua-chat (common on long tasks). ` +
        "Use the URL printed when you started wincua-chat (127.0.0.1, not an old tab). " +
        "After updating, tasks run in the background — keep this tab open and wait for poll updates."
      );
    }
    return msg;
  }

  async function pollJob(jobId, startLen) {
    let since = startLen;
    for (let i = 0; i < 3600; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      const { res, data } = await fetchJson(`/api/jobs/${jobId}?since=${since}`, { method: "GET" });
      if (!res.ok) {
        throw new Error(data.error || `poll failed ${res.status}`);
      }
      since = appendSlice(data.messages, since);
      if (busyDetail) {
        busyDetail.textContent = data.status === "running" ? `Working… (${data.steps || 0} planner rounds)` : "";
      }
      if (data.status !== "running") {
        return data;
      }
    }
    throw new Error("Job timed out in the UI after 1 hour — check the wincua-chat terminal");
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    appendMsg({ role: "user", content: text });
    input.value = "";
    sendBtn.disabled = true;
    busy.hidden = false;
  if (busyDetail) busyDetail.textContent = "Starting…";
    const beforeCount = renderedCount;
    try {
      const { res, data } = await fetchJson("/api/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      if (!res.ok) {
        appendMsg({ role: "assistant", content: data.error || "request failed" });
        return;
      }
      if (data.job_id) {
        await pollJob(data.job_id, beforeCount + 1);
        return;
      }
      (data.new_messages || []).forEach(appendMsg);
    } catch (err) {
      appendMsg({ role: "assistant", content: fetchFailedHint(err) });
    } finally {
      sendBtn.disabled = false;
      busy.hidden = true;
      if (busyDetail) busyDetail.textContent = "";
    }
  });

  refreshMeta().catch((err) => {
    statusPill.textContent = fetchFailedHint(err);
  });
})();