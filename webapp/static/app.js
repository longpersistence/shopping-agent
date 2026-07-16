const singleTab = document.getElementById("singleTab");
const chatTab = document.getElementById("chatTab");
const singleMode = document.getElementById("singleMode");
const chatMode = document.getElementById("chatMode");
const instructionInput = document.getElementById("instructionInput");
const runButton = document.getElementById("runButton");
const sendButton = document.getElementById("sendButton");
const resetButton = document.getElementById("resetButton");
const chatInput = document.getElementById("chatInput");
const chatLog = document.getElementById("chatLog");
const productId = document.getElementById("productId");
const runStatus = document.getElementById("runStatus");
const summaryText = document.getElementById("summaryText");
const traceList = document.getElementById("traceList");
const rawJson = document.getElementById("rawJson");
const sessionIdEl = document.getElementById("sessionId");
const healthStatus = document.getElementById("healthStatus");

let sessionId = `web-${Math.random().toString(16).slice(2, 10)}`;
sessionIdEl.textContent = sessionId;

singleTab.addEventListener("click", () => setMode("single"));
chatTab.addEventListener("click", () => setMode("chat"));
runButton.addEventListener("click", runSingle);
sendButton.addEventListener("click", sendChat);
resetButton.addEventListener("click", resetSession);

document.querySelectorAll("[data-example]").forEach((button) => {
  button.addEventListener("click", () => {
    instructionInput.value = button.dataset.example;
  });
});

fetch("/api/health")
  .then((response) => response.json())
  .then((data) => {
    healthStatus.textContent = `${data.products} 个商品 | ${data.model}`;
  })
  .catch(() => {
    healthStatus.textContent = "服务不可用";
    healthStatus.classList.add("error");
  });

function setMode(mode) {
  const isSingle = mode === "single";
  singleTab.classList.toggle("active", isSingle);
  chatTab.classList.toggle("active", !isSingle);
  singleMode.classList.toggle("active", isSingle);
  chatMode.classList.toggle("active", !isSingle);
}

async function runSingle() {
  const instruction = instructionInput.value.trim();
  if (!instruction) {
    showError("请输入购物需求。");
    return;
  }
  setBusy(true, "运行中");
  try {
    const result = await postJson("/api/run", { instruction });
    renderResult(result);
  } catch (error) {
    showError(error.message);
  } finally {
    setBusy(false);
  }
}

async function sendChat() {
  const message = chatInput.value.trim();
  if (!message) {
    showError("请输入对话消息。");
    return;
  }
  appendChat("user", message);
  chatInput.value = "";
  setBusy(true, "运行中");
  try {
    const result = await postJson("/api/chat", { session_id: sessionId, message });
    if (result.session_id) {
      sessionId = result.session_id;
      sessionIdEl.textContent = sessionId;
    }
    appendChat("agent", result.summary || "无结果说明");
    renderResult(result);
  } catch (error) {
    appendChat("agent", error.message);
    showError(error.message);
  } finally {
    setBusy(false);
  }
}

async function resetSession() {
  setBusy(true, "正在重置");
  try {
    await postJson("/api/reset", { session_id: sessionId });
    sessionId = `web-${Math.random().toString(16).slice(2, 10)}`;
    sessionIdEl.textContent = sessionId;
    chatLog.innerHTML = "";
    renderResult({
      purchased_product_id: null,
      summary: "会话已重置。",
      trace: [],
    });
  } catch (error) {
    showError(error.message);
  } finally {
    setBusy(false);
  }
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `Request failed: ${response.status}`);
  }
  return data;
}

function renderResult(result) {
  productId.textContent = result.purchased_product_id || "无";
  runStatus.textContent = result.purchased_product_id ? "已购买" : "未购买";
  summaryText.textContent = result.summary || "无结果说明";
  rawJson.textContent = JSON.stringify(result, null, 2);
  traceList.innerHTML = "";
  (result.trace || []).forEach((step, index) => {
    traceList.appendChild(renderTraceItem(step, index + 1));
  });
}

function renderTraceItem(step, index) {
  const li = document.createElement("li");
  const title = document.createElement("div");
  title.className = "trace-title";
  const left = document.createElement("span");
  left.textContent = `${index}. ${translateStep(step.step || "step")}`;
  const right = document.createElement("span");
  right.textContent = step.tool || step.status || step.to || "";
  title.append(left, right);

  const meta = document.createElement("div");
  meta.className = "trace-meta";
  meta.textContent = traceDescription(step);

  li.append(title, meta);
  return li;
}

function traceDescription(step) {
  if (step.step === "llm_tool_call") {
    return `DeepSeek 调用工具 ${step.tool}，参数：${compactJson(step.arguments)}`;
  }
  if (step.step === "tool_observation") {
    return `工具 ${step.tool} 返回：${compactJson(summarizeObservation(step.observation))}`;
  }
  if (step.step === "understand_requirement") {
    return compactJson(step.constraints);
  }
  if (step.step === "local_verify") {
    return step.passed ? "本地最终校验通过。" : `本地校验拒绝：${(step.violations || []).join("; ")}`;
  }
  if (step.step === "purchase_decision") {
    return `最终购买商品ID=${step.purchased_product_id || "null"}`;
  }
  if (step.step === "state_transition") {
    return `${step.from || "开始"} -> ${step.to}`;
  }
  if (step.step === "clarification") {
    return step.question || "";
  }
  return compactJson(step);
}

function summarizeObservation(observation) {
  if (!observation || typeof observation !== "object") {
    return observation;
  }
  const keys = [
    "status",
    "can_execute",
    "missing_fields",
    "conflicts",
    "candidate_count",
    "candidate_ids",
    "ranked_candidate_ids",
    "selected_product_id",
    "violations",
    "question",
    "reason",
  ];
  return Object.fromEntries(keys.filter((key) => key in observation).map((key) => [key, observation[key]]));
}

function compactJson(value) {
  if (value === undefined || value === null) {
    return "";
  }
  return JSON.stringify(value);
}

function appendChat(role, text) {
  const message = document.createElement("div");
  message.className = `message ${role}`;
  message.textContent = text;
  chatLog.appendChild(message);
  chatLog.scrollTop = chatLog.scrollHeight;
}

function setBusy(isBusy, label = "就绪") {
  runButton.disabled = isBusy;
  sendButton.disabled = isBusy;
  resetButton.disabled = isBusy;
  runStatus.textContent = isBusy ? label : runStatus.textContent || "就绪";
}

function showError(message) {
  productId.textContent = "无";
  runStatus.textContent = "错误";
  summaryText.textContent = message;
  rawJson.textContent = JSON.stringify({ error: message }, null, 2);
  traceList.innerHTML = "";
}

function translateStep(step) {
  const names = {
    state_transition: "状态转换",
    agent_mode: "Agent 模式",
    llm_response: "模型响应",
    llm_tool_call: "模型工具调用",
    tool_observation: "工具观察结果",
    understand_requirement: "需求理解",
    clarification: "主动追问",
    local_verify: "本地校验",
    purchase_decision: "购买决策",
    final_constraints: "最终约束",
  };
  return names[step] || step;
}
