"use strict";
const byId = id => document.getElementById(id);
const icons = {
  edit: '<path d="M13 5H5v14h14v-8M10 14l1-4 8-8 3 3-8 8z"/>',
  wave: '<path d="M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4"/>',
  play: '<path d="m8 5 11 7-11 7z"/>',
  replace: '<path d="M3 10a9 9 0 0 1 15-5l3 3m0-5v5h-5M21 14a9 9 0 0 1-15 5l-3-3m0 5v-5h5"/>',
  upload: '<path d="M12 15V3m-5 5 5-5 5 5M4 16v4h16v-4"/>',
  mic: '<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4m-4 0h8"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4"/>'
};
function icon(key) {
  return '<svg viewBox="0 0 24 24" aria-hidden="true">' + icons[key] + '</svg>';
}
document.querySelectorAll("[data-icon]").forEach(el => { el.innerHTML = icon(el.dataset.icon); });
const script = byId("script");
const dialog = byId("voice-dialog");
const deleteDialog = byId("delete-dialog");
const original = byId("voice-player");
const hint = byId("rec-hint");
let state = {voice: null, works: [], job: {status: "idle"}};
let ready = false, submitting = false, watching = false, flashTimer, retryTimer;
let selected = null, pendingClip = null, revision = 0, recorder, recordTimer, recordingStarted;
let preparing = false, saving = false, requestingMic = false;

async function api(path, options = {}) {
  const response = await fetch(path, {cache:"no-store", ...options, headers:{"X-Studio":"1", ...options.headers}});
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "操作没有完成，请再试一次。");
  return body;
}
function post(path, data) {
  return api(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
}
function say(text) {
  clearTimeout(flashTimer);
  byId("flash").textContent = text;
  byId("flash").hidden = false;
  flashTimer = setTimeout(() => { byId("flash").hidden = true; }, 3300);
}
function setNotice(message, error = false) {
  const area = byId("job-status");
  area.hidden = !message;
  area.textContent = message;
  area.classList.toggle("error", error);
}
function pauseOthers(keep) {
  document.querySelectorAll("audio").forEach(el => { if (el !== keep) el.pause(); });
}
document.addEventListener("play", e => { if (e.target.tagName === "AUDIO") pauseOthers(e.target); }, true);
function time(seconds) {
  const n = Math.round(seconds);
  return String(Math.floor(n / 60)).padStart(2, "0") + ":" + String(n % 60).padStart(2, "0");
}
function textElement(tag, cls, text) {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}
function draft(store = false) {
  const count = script.value.length;
  byId("count").textContent = count;
  byId("example").hidden = count > 0;
  if (store) {
    try {
      localStorage.setItem("panda-script", script.value);
      byId("draft-status").textContent = count ? "草稿已记住" : "";
    } catch { byId("draft-status").textContent = "此浏览器无法记住草稿"; }
  }
  byId("generate").disabled = !ready || !script.value.trim() || submitting || state.job.status === "running";
}
script.addEventListener("input", () => draft(true));
byId("example").onclick = () => {
  script.value = "你好，我是胖达。今天想跟你分享一个，刚刚发生的小故事。";
  draft(true);
  script.focus();
};
try {
  script.value = localStorage.getItem("panda-script") || "";
  const speed = localStorage.getItem("panda-speed");
  document.querySelectorAll("input[name=speed]").forEach(input => { if (input.value === speed) input.checked = true; });
} catch { /* Drafts are optional in private browsers. */ }
byId("speeds").onchange = () => {
  try { localStorage.setItem("panda-speed", document.querySelector("input[name=speed]:checked").value); } catch {}
};
function renderWorks(autoPlay = false, removedId = null) {
  const shelf = location.hash === "#shelf";
  byId("desk").hidden = shelf;
  document.body.classList.toggle("shelf", shelf);
  byId("all-works").hidden = shelf;
  byId("library-title").textContent = shelf ? "作品架" : "最近配音";
  byId(shelf ? "nav-desk" : "nav-shelf").removeAttribute("aria-current");
  byId(shelf ? "nav-shelf" : "nav-desk").setAttribute("aria-current", "page");
  const list = byId("works");
  if (removedId) list.querySelector('[data-work-id="' + removedId + '"]')?.remove();
  else list.replaceChildren();
  const works = shelf ? state.works : state.works.slice(0, 3);
  if (!works.length) {
    list.replaceChildren(textElement("p", "empty", ready ? "生成的配音会保存在这里。" : "正在读取作品…"));
    return;
  }
  for (const work of works.slice(list.children.length)) {
    const row = textElement("article", "work-row", "");
    row.dataset.workId = work.id;
    const disc = textElement("span", "disc", "");
    disc.setAttribute("aria-hidden", "true");
    const info = document.createElement("div");
    const date = new Date(work.created);
    const title = work.script.replace(/\s+/g, " ").trim();
    const display = textElement("div", "work-title", title);
    display.title = title;
    const dateText = date.toLocaleDateString("zh-CN", {month:"short", day:"numeric"}) + " " + date.toLocaleTimeString("zh-CN", {hour:"2-digit", minute:"2-digit"});
    info.append(display, textElement("div", "work-meta", dateText + "　·　" + time(work.seconds)));
    const actions = textElement("div", "row-actions", "");
    const play = textElement("button", "icon-button play", "");
    play.innerHTML = icon("play");
    play.title = selected === work.id ? "收起试听" : "试听这段配音";
    play.setAttribute("aria-label", play.title + "，" + title);
    play.setAttribute("aria-expanded", String(selected === work.id));
    play.onclick = () => { selected = selected === work.id ? null : work.id; renderWorks(true); };
    const download = textElement("a", "icon-button", "");
    download.href = "/audio/" + work.id + "?save";
    download.download = "胖达配音室-" + title.slice(0, 18) + ".wav";
    download.title = "保存声音文件";
    download.setAttribute("aria-label", download.title + "，" + title);
    download.innerHTML = icon("download");
    const remove = textElement("button", "text-button delete-work", "删除");
    remove.setAttribute("aria-label", "删除配音，" + title);
    remove.onclick = () => {
      deleteDialog.dataset.workId = work.id;
      const excerpt = Array.from(title);
      byId("delete-preview").textContent = "「" + excerpt.slice(0, 60).join("") + (excerpt.length > 60 ? "…" : "") + "」";
      byId("delete-meta").textContent = dateText + "　·　" + time(work.seconds);
      byId("delete-error").hidden = true;
      deleteDialog.showModal();
    };
    actions.append(play, download, remove);
    row.append(disc, info, actions);
    if (selected === work.id) {
      const details = textElement("div", "work-preview", "");
      const player = document.createElement("audio");
      player.controls = true;
      player.src = "/audio/" + work.id;
      player.setAttribute("aria-label", "配音试听");
      details.append(textElement("p", "", work.script), player);
      row.append(details);
      if (autoPlay) player.play().catch(() => say("点播放器里的播放键试听。"));
    }
    list.append(row);
  }
}
byId("cancel-delete").onclick = () => deleteDialog.close();
deleteDialog.addEventListener("cancel", event => {
  if (byId("confirm-delete").disabled) event.preventDefault();
});
byId("confirm-delete").onclick = async () => {
  const id = deleteDialog.dataset.workId;
  const index = state.works.findIndex(work => work.id === id);
  const confirmButton = byId("confirm-delete");
  const cancelButton = byId("cancel-delete");
  confirmButton.disabled = cancelButton.disabled = true;
  byId("delete-error").hidden = true;
  try {
    await api("/api/works/" + id + "/delete", {method:"POST"});
    if (selected === id) {
      document.querySelector(".work-preview audio")?.pause();
      selected = null;
    }
    state.works = state.works.filter(work => work.id !== id);
    if (state.job.status === "done" && state.job.id === id) setNotice("");
    deleteDialog.close();
    renderWorks(false, id);
    const buttons = document.querySelectorAll(".delete-work");
    (buttons[Math.min(index, buttons.length - 1)] || byId("library-title")).focus();
    say("已删除这条配音。");
  } catch {
    byId("delete-error").textContent = "未能确认删除结果，请再试一次。";
    byId("delete-error").hidden = false;
  } finally {
    confirmButton.disabled = cancelButton.disabled = false;
  }
};
function refreshVoice() {
  const voice = state.voice;
  byId("voice-meta").textContent = voice ? "本人原声　·　" + voice.seconds.toFixed(1) + " 秒" : "先录一句，或选一段自己的原声。";
  byId("voice-badge").hidden = !voice;
  byId("listen-voice").disabled = !voice;
  byId("edit-voice").lastChild.textContent = voice ? "更换录音" : "添加录音";
}
byId("listen-voice").onclick = async () => {
  if (!original.hidden && !original.paused) { original.pause(); return; }
  if (!original.hasAttribute("src")) original.src = "/audio/voice";
  original.hidden = false;
  try { await original.play(); } catch { say("请点播放器里的播放键。"); }
};
function connected(ok) {
  byId("connection").innerHTML = ok ? "<i></i>本机已连接" : "<i></i>连接中断";
  byId("connection").classList.toggle("online", ok);
}
async function refresh() {
  state = await api("/api/state");
  ready = true;
  connected(true);
  refreshVoice();
  renderWorks();
  draft();
}
async function watch() {
  if (watching) return;
  watching = true;
  try {
    while (state.job.status === "running") {
      setNotice(state.job.message);
      await new Promise(resolve => setTimeout(resolve, 700));
      state.job = await api("/api/job");
    }
    if (state.job.status === "done") {
      const completedId = state.job.id;
      selected = completedId;
      await refresh();
      setNotice(state.works.some(work => work.id === completedId) ? "配音好了，可在下方试听或保存。" : "");
    } else if (state.job.status === "failed") setNotice(state.job.message, true);
    else setNotice("");
  } catch { offline(); }
  finally { watching = false; draft(); }
}
function offline() {
  ready = false; connected(false); draft();
  setNotice("连接中断，正在重新连接配音室…", true);
  clearTimeout(retryTimer);
  retryTimer = setTimeout(start, 2500);
}
async function start() {
  try {
    await refresh();
    setNotice(state.job.status === "failed" ? state.job.message : "", state.job.status === "failed");
    if (state.job.status === "running") await watch();
  } catch { offline(); }
}
byId("generate").onclick = async () => {
  if (!state.voice) { openDialog(); return; }
  submitting = true; draft();
  try {
    state.job = await post("/api/generate", {script:script.value, speed:Number(document.querySelector("input[name=speed]:checked").value)});
    await watch();
  } catch (error) { setNotice(error.message, true); }
  finally { submitting = false; draft(); }
};
window.addEventListener("hashchange", () => { selected = null; renderWorks(); });

function editControls() {
  const recording = recorder?.state === "recording";
  byId("upload").disabled = preparing || saving || requestingMic || recording;
  byId("record").disabled = preparing || saving || requestingMic;
  byId("save-voice").disabled = preparing || saving || recording || requestingMic || !pendingClip || !byId("words").value.trim();
}
function openDialog() {
  pauseOthers(null);
  revision++;
  pendingClip = null;
  byId("review").hidden = true;
  hint.textContent = "建议在安静的房间里说 8 到 12 秒。";
  byId("rec-label").textContent = "直接录音";
  byId("file").value = "";
  editControls();
  dialog.showModal();
}
function closeDialog() { if (!saving) dialog.close(); }
byId("edit-voice").onclick = openDialog;
byId("cancel").onclick = closeDialog;
byId("close-dialog").onclick = closeDialog;
dialog.addEventListener("cancel", e => { if (saving) e.preventDefault(); });
dialog.addEventListener("close", () => {
  revision++;
  clearInterval(recordTimer);
  if (recorder?.state === "recording") recorder.stop();
  byId("staged-player").pause();
  preparing = false;
  requestingMic = false;
});
async function prepareClip(blob) {
  const turn = revision;
  if (!blob || blob.size > 30 * 1024 * 1024) { hint.textContent = "请选 30 MB 以内的声音文件。"; return; }
  preparing = true; pendingClip = null; editControls();
  byId("review").hidden = true;
  hint.textContent = "正在听写这段录音…";
  try {
    const result = await api("/api/prepare", {method:"POST", body:blob});
    if (turn !== revision) return;
    pendingClip = result;
    byId("words").value = result.words;
    byId("staged-player").src = "/audio/staged/" + result.token;
    byId("review").hidden = false;
    hint.textContent = "已选取 " + result.seconds.toFixed(1) + " 秒原声。";
  } catch (error) { if (turn === revision) hint.textContent = error.message; }
  finally { if (turn === revision) { preparing = false; editControls(); } }
}
byId("upload").onclick = () => byId("file").click();
byId("file").onchange = async e => { const file = e.target.files[0]; e.target.value = ""; if (file) await prepareClip(file); };
byId("record").onclick = async () => {
  if (recorder?.state === "recording") { recorder.stop(); return; }
  const turn = revision;
  let stream;
  try {
    requestingMic = true; editControls();
    stream = await navigator.mediaDevices.getUserMedia({audio:true});
    if (turn !== revision) { stream.getTracks().forEach(track => track.stop()); return; }
    const active = new MediaRecorder(stream);
    recorder = active;
    const chunks = [];
    active.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
    active.onstop = async () => {
      stream.getTracks().forEach(track => track.stop());
      if (turn !== revision) return;
      clearInterval(recordTimer);
      byId("rec-label").textContent = "直接录音";
      await prepareClip(new Blob(chunks, {type:active.mimeType}));
    };
    active.start();
    byId("rec-label").textContent = "结束录音";
    byId("staged-player").pause();
    hint.textContent = "正在录音，按「结束录音」即可。";
    recordingStarted = Date.now();
    recordTimer = setInterval(() => {
      const seconds = Math.floor((Date.now() - recordingStarted) / 1000);
      hint.textContent = "正在录音　" + time(seconds) + " / 00:20";
      if (seconds >= 20 && active.state === "recording") active.stop();
    }, 250);
  } catch {
    stream?.getTracks().forEach(track => track.stop());
    if (turn === revision) hint.textContent = "麦克风没打开，请允许使用麦克风，或选择已有录音。";
  } finally { if (turn === revision) { requestingMic = false; editControls(); } }
};
byId("words").oninput = editControls;
byId("save-voice").onclick = async () => {
  if (!pendingClip) return;
  saving = true; editControls();
  try {
    await post("/api/voice", {token:pendingClip.token, words:byId("words").value});
    original.pause(); original.removeAttribute("src"); original.load(); original.hidden = true;
    await refresh();
    dialog.close();
    say("已设为常用声音，下次打开会继续使用。");
  } catch (error) { hint.textContent = error.message; }
  finally { saving = false; editControls(); }
};
draft();
renderWorks();
start();
