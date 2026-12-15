"use strict";
const el = id => document.getElementById(id);
const audio = el("audio");
let cursor = 0, running = false, epoch = 0, waits = 0, buffering = true;
let objectUrl = null, current = null, hosts = ["Agent A", "Agent B"];
let controller = null, timer = null;
const set = (id, value) => { el(id).textContent = String(value); };
const name = agent => hosts[agent === "A" ? 0 : 1];
function status(text) { set("status", text); }
function clearClip() {
  audio.pause(); audio.removeAttribute("src"); audio.load();
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = null; current = null;
  el("hostA").classList.remove("active"); el("hostB").classList.remove("active");
  set("speaker", "STANDBY"); set("caption", "");
}
function controls() {
  el("play").disabled = running; el("pause").disabled = !running;
  el("start").disabled = running; el("buffer").disabled = running;
}
function stop(message) {
  running = false; epoch++;
  if (controller) controller.abort();
  if (timer) clearTimeout(timer);
  controller = null; timer = null;
  clearClip(); controls(); status(message);
}
async function get(path, signal) {
  const response = await fetch(path, {cache:"no-store", signal});
  if (!response.ok) throw new Error("Local data unavailable (" + response.status + ")");
  return response;
}
function show(data) {
  hosts = data.hosts;
  set("topic", current ? current.topic : (data.clips[0]?.topic || data.topic)); set("nameA", hosts[0]); set("nameB", hosts[1]);
  set("modelA", data.models[0]); set("modelB", data.models[1]);
  set("cursor", cursor); set("ready", data.clips.length);
  set("seconds", data.buffer_seconds.toFixed(1) + " s");
  set("committed", data.committed); set("waits", waits);
  set("health", data.health ? "Service snapshot: " + data.health.state + " · " + data.health.updated_at : "No service snapshot");
  showCallerHealth(data);
  showStationHealth(data);
  showSupervisor(data);
  showPlayout(data);
  const history = el("history");
  history.replaceChildren(...data.history.map(turn => {
    const li = document.createElement("li");
    li.textContent = name(turn.agent) + ": " + turn.text;
    return li;
  }));
}
function showCallerHealth(data) {
  const h=data.caller_health;
  const fresh=h && !h.stale;
  const last=fresh?h.latency?.last:null;
  set("callLatency",last?last.total.toFixed(1)+" s":"—");
  set("callDelivered",fresh?h.latency?.delivered??"—":"—");
  const stages=[["Hold / worker queue","hold_and_queue"],["Whisper","transcription"],["Input moderation","input_moderation"],["Host pickup","host_pickup"],["Reply / moderation","host_reply_and_moderation"],["TTS queue / retrieval","tts_queue_and_poll"]];
  el("callTiming").replaceChildren(...(last?stages:[]).map(([label,key])=>{
    const li=document.createElement("li");li.textContent=label+" · "+last[key].toFixed(2)+" s";return li;
  }));
  const values=fresh?[h.queue.waiting,h.queue.screened,h.queue.active,h.stats?.screened,h.stats?.rejected,h.stats?.turns,h.stats?.errors]:[];
  ["callWaiting","callScreened","callActive","callAccepted","callRejected","callTurns","callErrors"].forEach((id,i)=>set(id,values[i]??"—"));
  if(!data.caller_health_configured) set("callHealth","Telemetry not configured");
  else if(!h) set("callHealth","Caller telemetry unavailable");
  else if(h.stale) set("callHealth","Caller telemetry stale · "+h.age_seconds+" s old");
  else set("callHealth",(h.enabled?"Calls open":"Calls closed")+" · "+h.phase.replaceAll("_"," ")+" · "+(h.worker_running?"worker running":"worker stopped")+(h.fault?" · "+h.fault.replaceAll("_"," "):""));
}
function showStationHealth(data) {
  const h=data.station_health;
  const fresh=h&&!h.stale;
  set("stationHealth",!data.station_health_configured?"Telemetry not configured":!h?"Telemetry unavailable":h.stale?"Telemetry stale · "+h.age_seconds+" s old":"Sample age "+h.age_seconds+" s");
  const gpu=fresh&&h.gpu.state==="ok"?h.gpu.value:[];
  el("gpuList").replaceChildren(...gpu.map(g=>{
    const li=document.createElement("li");
    li.textContent="GPU "+g.index+" · "+g.temperature_c+" °C · "+g.utilization_pct+"% utilization · "+g.memory_used_mib+" / "+g.memory_total_mib+" MiB VRAM";
    return li;
  }));
  set("gpuStatus",gpu.length?"NVIDIA metrics":fresh?h.gpu.state.replaceAll("_"," "):"—");
  const o=fresh&&h.obs.state==="ok"?h.obs.value:null;
  set("obsStatus",o?(o.reconnecting?"Reconnecting":o.streaming?"Main stream active":"Main stream inactive")+" · "+(o.recording?"Recording":"Not recording"):fresh?h.obs.state.replaceAll("_"," "):"—");
  set("obsFps",o?o.fps.toFixed(1):"—");
  set("obsSkipped",o?o.stream_skipped+" / "+o.stream_frames:"—");
  set("obsRender",o?o.render_skipped:"—");
  set("obsOutput",o?o.output_skipped:"—");
  set("obsUptime",o?Math.floor(o.stream_duration_ms/60000)+" min":"—");
}
function showSupervisor(data) {
  const h=data.supervisor_health;
  set("supervisorHealth",!data.supervisor_health_configured?"Supervisor not configured":!h?"Supervisor telemetry unavailable":h.result?"Last run: "+h.result.reason.replaceAll("_"," ")+" · exit "+h.result.exit_code:h.stale?"Supervisor telemetry stale · "+h.age_seconds+" s old":"Process status · "+h.age_seconds+" s old");
  el("serviceList").replaceChildren(...(h&&!h.stale?h.services:[]).map(s=>{
    const li=document.createElement("li");
    li.textContent=s.role+" · "+s.state+" · "+s.restarts+" restart(s)"+(s.state==="backoff"?" · retry in "+s.retry_in_seconds+" s":s.state==="running"?" · "+Math.floor(s.uptime_seconds)+" s uptime":"")+(s.exit_code!==null?" · last exit "+s.exit_code:"");
    return li;
  }));
}
function showPlayout(data) {
  const h=data.playout_health,fresh=h&&!h.stale;
  set("playoutStatus",!data.playout_health_configured?"Not configured":!h?"Unavailable":h.stale?"Stale · "+h.age_seconds+" s old":h.phase+" · preparation "+h.producer+(h.underflows?" · device underflow detected":""));
  set("playoutSeconds",fresh?(h.frames/48000).toFixed(1)+" s":"—");
  set("playoutReserve",fresh?(h.reserve_frames/48000).toFixed(1)+" s":"—");
  set("playoutEvents",fresh?h.events:"—");
  set("playoutRetries",fresh?h.retries:"—");
  set("playoutUnderflows",fresh?h.underflows:"—");
}
function schedule(id, delay=500) {
  if (id !== epoch || !running) return;
  timer = setTimeout(() => pump(id), delay);
}
async function pump(id) {
  if (id !== epoch || !running) return;
  controller = new AbortController();
  const signal = controller.signal;
  try {
    const data = await (await get("/api/status/" + cursor, signal)).json();
    if (id !== epoch || !running) return;
    show(data);
    if (current) { schedule(id); return; }
    const minimum = buffering ? Number(el("buffer").value) : 0;
    if (!data.clips.length || (data.buffer_seconds < minimum && !data.buffer_capped)) {
      if (!buffering) { waits++; buffering = true; }
      set("waits", waits); status("Buffering — waiting for " + minimum + " s of ready audio");
      schedule(id); return;
    }
    const clip = data.clips[0];
    const blob = await (await get("/api/audio/" + cursor, signal)).blob();
    if (id !== epoch || !running) return;
    objectUrl = URL.createObjectURL(blob);
    current = clip; buffering = false;
    set("topic", clip.topic);
    audio.src = objectUrl;
    await audio.play();
    if (id !== epoch || !running) return;
    status("Playing turn " + cursor);
    updateCaption();
    schedule(id);
  } catch (error) {
    if (id === epoch && running) stop("Playback stopped: " + error.message + ". Start again to retry this turn.");
  }
}
function updateCaption() {
  if (!current) return;
  const speaking = !audio.paused && !audio.ended && audio.currentTime < current.speech_duration;
  el("hostA").classList.toggle("active", speaking && current.agent === "A");
  el("hostB").classList.toggle("active", speaking && current.agent === "B");
  set("speaker", speaking ? current.speaker : "TRANSITION");
  set("caption", speaking ? current.caption : "");
}
audio.addEventListener("timeupdate", updateCaption);
audio.addEventListener("playing", updateCaption);
audio.addEventListener("waiting", () => { if(current && running) status("Audio device buffering"); });
audio.addEventListener("ended", () => {
  if (!running || !current) return;
  cursor++; el("start").value = cursor;
  clearClip();
  if (timer) clearTimeout(timer);
  if (controller) controller.abort();
  epoch++; pump(epoch);
});
audio.addEventListener("error", () => { if(running && current) stop("Audio playback failed. Retry the current turn."); });
el("play").addEventListener("click", () => {
  const start = Number(el("start").value);
  if (!Number.isSafeInteger(start) || start < 0 || start > 999999999999) { status("Invalid start turn"); return; }
  cursor = start; waits = 0; buffering = true; running = true; controls(); pump(++epoch);
});
el("pause").addEventListener("click", () => stop("Paused — restart replays the current turn"));
controls();
let passiveBusy = false;
async function monitor() {
  if (running || passiveBusy || document.hidden) return;
  passiveBusy = true;
  const generation = epoch;
  try {
    const data = await (await get("/api/status/" + cursor, AbortSignal.timeout(5000))).json();
    if (!running && generation === epoch) { show(data); status("Monitoring · select Start playback to listen"); }
  } catch (error) { if (!running && generation === epoch) status(error.message); }
  finally { passiveBusy = false; }
}
monitor();
setInterval(monitor, 3000);
document.addEventListener("visibilitychange", monitor);
