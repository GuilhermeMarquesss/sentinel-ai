"use strict";
const el = id => document.getElementById(id);
const set = (id, value) => { el(id).textContent = value; };
const label = text => text.replaceAll("_", " ").replace(/^./, s => s.toUpperCase());
const time = stamp => new Date(stamp).toLocaleTimeString();
const terminal = ["failed","completed","rejected","cancelled"];
const path = id => "/v1/runs/" + id;
const node = (tag, text) => {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
};
let selected, stream, current, events = [], version = 0;
let reviewKey, reviewing = false;

async function request(url, body, token, key) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (key) headers["Idempotency-Key"] = key;
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(url, {
    method: body ? "POST" : "GET", headers, cache: "no-store",
    body: body ? JSON.stringify(body) : undefined
  });
  const data = await response.json();
  if (!response.ok) throw Error(label(data.detail?.code || "request_failed"));
  return data;
}

function showError(error) { set("message",error.message); }

async function recent() {
  const rows = await request("/v1/runs");
  const buttons = rows.map(row => {
    const button = node("button",label(row.tool_name || "text_request"));
    button.append(node("small",row.run_id.slice(0,8) + " · " + time(row.created_at)),
                  node("small",label(row.status)));
    button.setAttribute("aria-current",String(row.run_id === selected));
    button.onclick = () => select(row.run_id);
    return button;
  });
  el("recent").replaceChildren(...buttons);
  if (!selected && rows.length) select(rows[0].run_id);
}

function timeline() {
  const spans = events.filter(e => e.kind === "span");
  const sum = field => spans.reduce((n,s) => n + (s[field] ?? 0),0);
  set("latency",spans.length ? sum("duration_ms").toFixed(1)+" ms" : "—");
  for (const [id,key] of [["in","input_tokens"],["out","output_tokens"]]) {
    set(id,spans.some(s => key in s) ? sum(key) : "—");
  }
  el("timeline").replaceChildren(...events.map(e => {
    const item = node("li",label(e.status || e.tool || e.operation));
    const fields = [time(e.at)];
    if (e.operation) fields.push(e.outcome, e.duration_ms+" ms");
    if (e.scores?.length) fields.push("Best match " + e.scores[0].toFixed(3));
    if (e.snapshot) fields.push("Imported state");
    item.append(node("small",fields.join(" · ")));
    if (e.trace_id) item.title = "Trace " + e.trace_id;
    return item;
  }));
}

function render(run) {
  current = run;
  const tool = run.tool_result;
  const approval = run.approval;
  set("uuid",run.run_id);
  set("title",tool?.status ? "Purchase proposal" : tool ? "Supplier lookup" : "Run details");
  set("status",label(run.status));
  el("status").dataset.state = run.status;
  set("output",run.output || (run.error && label(run.error)) ||
    (run.status === "awaiting_approval" ? "Review the proposed purchase below." : label(run.status)));
  set("tool",tool?.status ? tool.supplier_id+" · "+(tool.amount_cents/100).toFixed(2)+" "+tool.currency :
    tool ? tool.name+" · "+tool.supplier_id+" · "+(tool.active ? "Active" : "Inactive") : "");
  el("approval").hidden = !approval && !run.approval_events.length;
  el("review").hidden = run.status !== "awaiting_approval";
  el("cancel").hidden = terminal.includes(run.status);
  const history = run.approval_events.map(e => time(e.occurred_at)+" · "+label(e.event)+" · "+e.actor);
  if (approval) history.push("Deadline · "+new Date(approval.expires_at).toLocaleString(), "Hash · "+approval.payload_hash);
  set("history",history.join("\n"));
  set("count",new Set(run.evidence.map(h => h.document_id)).size);
  set("sources",run.evidence.length ? "" : "No sources retrieved.");
  for (const hit of run.evidence) {
    const details = node("details","");
    details.append(node("summary",hit.source+" · "+hit.score.toFixed(3)),
      node("p",hit.quote),node("small",hit.category+" · Characters "+hit.start_offset+"–"+hit.end_offset+" · SHA-256 "+hit.sha256));
    el("sources").append(details);
  }
  set("evaluations",run.evaluations.map(e => label(e.metric)+" · "+e.score.toFixed(3)).join("\n") ||
    "No evaluation recorded for this run.");
  el("detail").hidden = false;
}

async function update() {
  const sequence = ++version;
  const run = await request(path(selected));
  if (sequence === version) render(run);
}

function select(id) {
  if (reviewing) return;
  stream?.close();
  selected = id;
  reviewKey = null;
  events = [];
  el("review").reset();
  el("detail").hidden = true;
  el("empty").hidden = true;
  set("message","");
  set("connection","Connecting");
  timeline();
  update().catch(showError);
  recent().catch(showError);
  const channel = new EventSource(path(id)+"/events");
  stream = channel;
  channel.onopen = () => { if (channel === stream) set("connection","Live"); };
  channel.onerror = () => { if (channel === stream) set("connection","Reconnecting"); };
  channel.addEventListener("progress",event => {
    if (channel !== stream) return;
    const data = JSON.parse(event.data);
    events.push(data);
    timeline();
    if (data.kind === "status") update().catch(showError);
  });
  channel.addEventListener("end",() => {
    channel.close();
    if (channel !== stream) return;
    set("connection","Stream closed");
    update().catch(showError);
    recent().catch(showError);
  });
}

el("refresh").onclick = () => selected ? select(selected) : recent().catch(showError);
el("create").onclick = () => el("new").showModal();
el("close").onclick = () => el("new").close();
el("new").onclose = () => { el("launch").reset(); fields(); set("launchError",""); };
function fields() {
  const operation = el("operation").value;
  const draft = operation === "propose_purchase";
  el("supplierLabel").hidden = !operation;
  for (const id of ["amount","buyer"]) {
    el(id+"Label").hidden = !draft;
    el(id).disabled = !draft;
    el(id).required = draft;
  }
}
el("operation").onchange = fields;
fields();
el("launch").onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  const body = {prompt:el("prompt").value};
  if (el("retrieve").checked) body.retrieval = {};
  const name = el("operation").value;
  const draft = name === "propose_purchase";
  if (name) {
    const args = {supplier_id:el("supplier").value};
    if (draft) Object.assign(args,{amount_cents:Number(el("amount").value),currency:"USD"});
    body.tool_request = {name,arguments:args};
  }
  try {
    const run = await request("/v1/runs",body,draft ? el("buyer").value : "");
    el("new").close();
    select(run.run_id);
  } catch (error) { set("launchError",error.message); }
  finally { button.disabled = false; el("buyer").value = ""; }
};

el("review").onsubmit = async event => {
  event.preventDefault();
  if (reviewing) return;
  reviewing = true;
  const input = el("review").querySelector("input");
  const decision = event.submitter.value;
  if (reviewKey?.decision !== decision) reviewKey = {decision,key:crypto.randomUUID()};
  try {
    await request(path(selected)+"/approval",
      {decision,payload_hash:current.approval.payload_hash},input.value,reviewKey.key);
    set("message","");
    await update();
  } catch (error) { showError(error); }
  finally { input.value = ""; reviewing = false; }
};
el("cancel").onclick = () => el("cancelBox").showModal();
el("back").onclick = () => el("cancelBox").close();
el("cancelBox").onclose = () => { el("stop").reset(); set("cancelError",""); };
el("stop").onsubmit = async event => {
  event.preventDefault();
  const input = el("stop").querySelector("input");
  try {
    await request(path(selected)+"/cancel",{},input.value);
    el("cancelBox").close();
    await update();
  } catch (error) { set("cancelError",error.message); }
  finally { input.value = ""; }
};
recent().catch(showError);
