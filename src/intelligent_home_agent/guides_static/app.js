import {
  addDays,
  clock,
  defaultMoment,
  draftLog,
  duration,
  effortHue,
  effortWord,
  estimate,
  finalLog,
  gauge,
  localDate,
  localTime,
  nextWork,
  plannedLog,
  remaining,
  setEffort,
  startedAt,
  tapRound,
  timeline,
  weekDays,
  weekStart,
} from "./plan.js";

const $ = (selector) => document.querySelector(selector);
const view = $("#view");
const store = {
  get: (key, fallback) => {
    try {
      return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
      return fallback;
    }
  },
  set: (key, value) => localStorage.setItem(key, JSON.stringify(value)),
  drop: (key) => localStorage.removeItem(key),
};
// The app's words, in the user's language: the server sends them (app.json) before
// anything is shown. t("key", {n: 2}) fills {n}; a word with plural forms picks its own.
let WORDS = {};
let LANG = "en";
let FEATURES = {};

function t(key, vars = {}) {
  let text = WORDS[key];
  if (text == null) return key;
  if (typeof text === "object" && !Array.isArray(text)) {
    text = text[new Intl.PluralRules(LANG).select(Number(vars.n) || 0)] ?? text.other;
  }
  return String(text).replace(/\{(\w+)\}/g, (whole, name) => (name in vars ? String(vars[name]) : whole));
}

// The same, where a loop's own variable is named t (the timers).
const tr = t;

function words(key) {
  return Array.isArray(WORDS[key]) ? WORDS[key] : [];
}

const BADGES = { workout: "🏋️", recipe: "🍳", guide: "🧭" };
let KINDS = {};
let FEELINGS = [];
let QUICK_NOTES = [];

// Everything the code shows that comes from the words, once they are there.
function applyWords() {
  KINDS = Object.fromEntries(
    Object.entries(BADGES).map(([kind, badge]) => [kind, { title: t(`kind_${kind}`), badge, kicker: t(`kicker_${kind}`) }]),
  );
  const faces = ["😫", "😣", "😐", "🙂", "😄"];
  FEELINGS = faces.map((face, i) => [i + 1, face, words("feelings")[i] || String(i + 1)]);
  QUICK_NOTES = words("quick_notes");
  PHASES = Object.fromEntries(["prepare", "work", "rest", "round-rest", "circuit-rest"].map((k) => [k, t(`phase_${k}`)]));
  MOMENTS = Object.fromEntries(["breakfast", "lunch", "snack", "aperitif", "dinner"].map((k) => [k, t(`moment_${k}`)]));
  SOURCES = { later: t("source_later"), chat: t("source_chat") };
  WEEKDAY_LETTERS = words("weekday_letters");
  WEEKDAYS_LOCAL = words("weekdays");
  RUN_STATUS = { running: t("run_running"), done: t("run_done"), "needs-you": t("run_needs_you"), failed: t("run_failed") };
  document.documentElement.lang = LANG;
  $("#back").setAttribute("aria-label", t("back"));
  $("#back-label").textContent = t("back");
  $("#timers").setAttribute("aria-label", t("timers"));
}

async function loadWords() {
  try {
    const response = await fetch("app.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const app = await response.json();
    WORDS = app.words || {};
    LANG = app.language || "en";
    FEATURES = app.features || {};
  } catch {
    // Offline the first time: the service worker has no copy yet, the keys show.
  }
  applyWords();
}
const RUN_TTL_MS = 6 * 3600 * 1000;
const RING = 2 * Math.PI * 54;
const MINI_RING = 2 * Math.PI * 16;
const SVG = "http://www.w3.org/2000/svg";
const ICONS = {
  camera:
    "M9 4 7.2 6H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-3.2L15 4H9zm3 4.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9zm0 2a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  pencil:
    "M3 17.25V21h3.75L17.8 9.94l-3.75-3.75L3 17.25zM20.7 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z",
  trash: "M6 7h12l-1 13a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2L6 7zm3-4h6l1 2h4v2H4V5h4l1-2z",
  play: "M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z",
  pause: "M6.5 5h4v14h-4zM13.5 5h4v14h-4z",
  prev: "M5 5h2.5v14H5zM20 6.1v11.8a1 1 0 0 1-1.55.84L9.6 13.2a1.4 1.4 0 0 1 0-2.4l8.85-5.54A1 1 0 0 1 20 6.1z",
  next: "M16.5 5H19v14h-2.5zM4 6.1v11.8a1 1 0 0 0 1.55.84l8.85-5.54a1.4 1.4 0 0 0 0-2.4L5.55 5.26A1 1 0 0 0 4 6.1z",
  check: "M9.5 16.6 4.9 12l-1.6 1.6 6.2 6.2L20.7 8.6 19.1 7z",
  close: "M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.6z",
  sound: "M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z",
  mute: "M3 9v6h4l5 5V4L7 9H3zm13.6 3 2.7-2.7-1.4-1.4-2.7 2.7-2.7-2.7-1.4 1.4 2.7 2.7-2.7 2.7 1.4 1.4 2.7-2.7 2.7 2.7 1.4-1.4z",
};

// Every node is built here with text content only: a guide's words never become markup.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    // Through CSSOM: the page's CSP refuses style attributes.
    else if (key === "style") node.style.cssText = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false || child === "") continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function icon(name) {
  return svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));
}

let lastDepth = 0;

// The view's content as a page sliding in, from the left when going back.
function render(...children) {
  // A category (#/c/sport) sits one level above its guides (#/g/id), though as long.
  const depth = location.hash.split("/").length - (location.hash.startsWith("#/c/") ? 1 : 0);
  const back = depth < lastDepth;
  lastDepth = depth;
  view.replaceChildren(el("div", { class: `page${back ? " back" : ""}` }, children));
  window.scrollTo(0, 0);
  document.body.classList.add("ready");
}

async function api(path, options = {}) {
  const response = await fetch(`api/${path}`, { cache: "no-store", ...options });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function toast(text, ms = 3200) {
  const box = $("#toast");
  box.textContent = text;
  box.hidden = false;
  // Restarts the drop-in animation.
  box.style.animation = "none";
  void box.offsetWidth;
  box.style.animation = "";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (box.hidden = true), ms);
}

function setHeader(title, back, { compact = false, label = t("app_name") } = {}) {
  $("#heading").textContent = title;
  document.title = title || t("app_name");
  document.body.classList.toggle("compact", compact);
  $("#back").hidden = !back;
  $("#back-label").textContent = label;
  $("#back").onclick = back
    ? () => {
        haptic();
        back();
      }
    : null;
}

window.addEventListener(
  "scroll",
  () => document.body.classList.toggle("scrolled", window.scrollY > 40),
  { passive: true },
);

// --- Sound, haptics, speech and the screen kept on ---------------------------------------

let soundOn = store.get("sound", true);
let audio = null;

function unlockAudio() {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!audio && Context) audio = new Context();
  if (audio && audio.state === "suspended") audio.resume();
}

// A soft bell: a sine with a fifth above, fading out.
function beep(frequency = 880, ms = 180, times = 1) {
  if (!soundOn || !audio) return;
  for (let i = 0; i < times; i++) {
    const start = audio.currentTime + (i * (ms + 90)) / 1000;
    for (const [ratio, level] of [
      [1, 0.45],
      [1.5, 0.12],
    ]) {
      const osc = audio.createOscillator();
      const gain = audio.createGain();
      osc.type = "sine";
      osc.frequency.value = frequency * ratio;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(level, start + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + ms / 1000);
      osc.connect(gain).connect(audio.destination);
      osc.start(start);
      osc.stop(start + ms / 1000 + 0.03);
    }
  }
}

// Vibrates where the browser can; on iOS, a switch toggled under the hood gives the
// system's haptic tick (Safari 18 and later, during a touch).
function haptic(pattern = 12) {
  if (navigator.vibrate) {
    navigator.vibrate(pattern);
    return;
  }
  $("#haptic").click();
}

function say(text) {
  if (!soundOn || !("speechSynthesis" in window)) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = t("speech_lang");
  utterance.rate = 1.05;
  speechSynthesis.cancel();
  speechSynthesis.speak(utterance);
}

function renderSoundButton() {
  const button = $("#sound");
  button.replaceChildren(icon(soundOn ? "sound" : "mute"));
  button.setAttribute("aria-label", soundOn ? t("sound_off") : t("sound_on"));
}

let wakeLock = null;
let wantAwake = false;

async function keepAwake(on) {
  wantAwake = on;
  if (on && !wakeLock && "wakeLock" in navigator) {
    try {
      wakeLock = await navigator.wakeLock.request("screen");
      wakeLock.addEventListener("release", () => (wakeLock = null));
    } catch {
      wakeLock = null;
    }
  } else if (!on && wakeLock && !timers.length) {
    wakeLock.release();
    wakeLock = null;
  }
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") {
    if (wantAwake || timers.length) keepAwake(true);
    tick();
  }
});
document.addEventListener("pointerdown", unlockAudio);

// --- Formats -----------------------------------------------------------------------------

function amount(exercise) {
  const parts = [];
  if (exercise.reps) {
    parts.push(/^\d+$/.test(exercise.reps) ? t("n_reps", { n: exercise.reps }) : exercise.reps);
  }
  if (exercise.duration) parts.push(duration(exercise.duration));
  return parts.join(" · ");
}

function when(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(LANG, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// "2 sessions": the word with its plural form, from WORDS.
function plural(n, key) {
  return t(key, { n });
}

// A clock time as the user's language writes it ("18:30", "18 h 30").
function hm(time) {
  const [h, m] = (time || "").split(":");
  return m == null ? time || "" : t("time_format", { h, m });
}

function picture(src, alt) {
  return src ? el("img", { class: "picture", src, alt, loading: "lazy" }) : null;
}

function rpeDot(effort) {
  return el("span", {
    class: "rpe-dot",
    title: [effort.rpe && t(`effort_${effortWord(effort.rpe)}`), effort.note].filter(Boolean).join(" · "),
    style: effort.rpe ? `background:hsl(${effortHue(effort.rpe)} 70% 45%)` : "background:var(--faint)",
    text: effort.rpe || "✎",
  });
}

// Restarts an element's entrance animation.
function swap(node) {
  node.classList.remove("swap");
  void node.offsetWidth;
  node.classList.add("swap");
}

// --- Home --------------------------------------------------------------------------------

// A category of the home screen: its badge, name and one line under it.
function categoryTile(href, kind, badge, title, sub, action) {
  return el(
    "div",
    { class: "card tile category", "data-kind": kind },
    el(
      "a",
      { class: "category-link", href, onclick: () => haptic() },
      el("span", { class: "badge", text: badge }),
      el("span", { class: "body" }, el("strong", { text: title }), el("span", { class: "sub", text: sub })),
      !action && el("span", { class: "chevron", text: "›" }),
    ),
    action,
  );
}

// The home screen shows the categories only; each opens its own page.
async function showHome() {
  setHeader(t("app_name"), null);
  keepAwake(false);
  const [listed, journal] = await Promise.allSettled([
    api("guides"),
    FEATURES.meals ? api(`meals?date=${localDate(new Date())}`) : Promise.reject(new Error("off")),
  ]);
  const guides = listed.status === "fulfilled" ? listed.value.guides : [];
  const today = new Date().toLocaleDateString(LANG, { weekday: "long", day: "numeric", month: "long" });
  const meals = journal.status === "fulfilled" ? journal.value.totals : null;
  const counts = { workout: "n_programmes", recipe: "n_recipes", guide: "n_guides" };
  render(
    el("div", { class: "kicker", text: today }),
    el("h1", { class: "large-title", text: t("app_name") }),
    FEATURES.meals &&
      categoryTile(
        "#/meals",
        "meal",
        "🥗",
        t("journal"),
        meals
          ? meals.meals
            ? [t("today"), plural(meals.meals, "n_meals"), meals.estimated && t("n_g_protein", { n: meals.protein_g })].filter(Boolean).join(" · ")
            : t("nothing_today")
          : t("journal_sub"),
        photoButton((photo) => openMealSheet(localDate(new Date()), photo), "round-icon category-action meal-accent", icon("camera")),
      ),
    Object.entries(KINDS).map(([kind, meta]) => {
      const mine = guides.filter((g) => g.kind === kind);
      if (!mine.length && kind !== "workout") return null;
      const sub = mine.length ? plural(mine.length, counts[kind]) : t("workout_sub");
      return categoryTile(`#/c/${kind}`, kind, meta.badge, meta.title, sub);
    }),
    FEATURES.notes && [
      el("h2", { text: t("coding_heading") }),
      categoryTile("#/reminders", "reminder", "🔔", t("reminders"), t("reminders_sub")),
      categoryTile("#/handoffs", "handoff", "🤝", t("handoffs"), t("handoffs_sub")),
    ],
    listed.status === "rejected" && el("p", { class: "muted center small", text: t("offline_kept") }),
  );
}

function guideTile(g) {
  const meta = KINDS[g.kind];
  return el(
    "a",
    { class: "card tile", "data-kind": g.kind, href: `#/g/${encodeURIComponent(g.id)}`, onclick: () => haptic() },
    el("span", { class: "badge", text: meta.badge }),
    el(
      "span",
      { class: "body" },
      el("strong", { text: g.title }),
      el("span", {
        class: "sub",
        text:
          g.kind === "workout"
            ? (g.sessions || []).join(" · ")
            : [plural(g.steps, "n_steps"), g.duration_minutes && duration(g.duration_minutes * 60)].filter(Boolean).join(" · "),
      }),
    ),
    el("span", { class: "chevron", text: "›" }),
  );
}

// One category's guides; Sport opens on the history of the sessions done.
async function showCategory(kind) {
  const meta = KINDS[kind];
  if (!meta) {
    location.hash = "";
    return;
  }
  keepAwake(false);
  setHeader(meta.title, () => (location.hash = ""));
  let guides;
  try {
    guides = (await api("guides")).guides.filter((g) => g.kind === kind);
  } catch {
    render(empty("📡", t("offline_nothing")));
    return;
  }
  render(
    el("div", { class: "kicker", text: t("app_name") }),
    el("h1", { class: "large-title", text: meta.title }),
    kind === "workout" && historyCard(),
    guides.length
      ? guides.map(guideTile)
      : empty(meta.badge, kind === "workout" ? t("no_programme") : t("nothing_here")),
  );
}

function empty(glyph, text) {
  return el("div", { class: "empty" }, el("div", { class: "glyph", text: glyph }), el("p", { text }));
}

// --- A guide -----------------------------------------------------------------------------

async function loadGuide(id) {
  return api(`guides/${encodeURIComponent(id)}`);
}

async function showGuide(id) {
  keepAwake(false);
  let data;
  try {
    data = await loadGuide(id);
  } catch {
    setHeader("", () => (location.hash = ""));
    render(empty("🔍", t("guide_not_found")));
    return;
  }
  setHeader(data.guide.title, () => (location.hash = `#/c/${data.guide.kind}`), { label: KINDS[data.guide.kind].title });
  if (data.guide.kind === "workout") workoutPage(data.guide, data.logs);
  else stepsPage(data.guide);
}

function workoutPage(guide, logs) {
  const run = store.get(`run:${guide.id}`, null);
  const resumable = run && Date.now() - run.updated < RUN_TTL_MS && guide.sessions[run.session];
  render(
    el("div", { class: "kicker", text: KINDS.workout.kicker }),
    el("h1", { class: "large-title", text: guide.title }),
    guide.description && el("p", { class: "lead", text: guide.description }),
    el(
      "div",
      { class: "chips" },
      el("span", { class: "chip accent", text: plural(guide.sessions.length, "n_sessions") }),
      guide.equipment && el("span", { class: "chip", text: `🏋️ ${guide.equipment}` }),
    ),
    resumable &&
      el(
        "button",
        {
          class: "btn primary",
          type: "button",
          onclick: () => {
            haptic();
            unlockAudio();
            location.hash = `#/g/${guide.id}/run/${run.session}`;
          },
        },
        icon("play"),
        t("resume_session", { name: guide.sessions[run.session].name }),
      ),
    guide.sessions.map((session, s) => sessionCard(guide, session, s)),
    pastSessions(guide, logs),
  );
}

function sessionCard(guide, session, s) {
  const exercises = session.circuits.reduce((n, c) => n + c.exercises.length, 0);
  return el(
    "section",
    { class: "card" },
    el("h2", { style: "margin-top:0", text: session.name }),
    el(
      "div",
      { class: "chips" },
      el("span", { class: "chip", text: `⏱ ~${duration(Math.round(estimate(session) / 60) * 60)}` }),
      el("span", { class: "chip", text: plural(exercises, "n_exercises") }),
    ),
    session.notes && el("p", { class: "muted small", text: session.notes }),
    session.circuits.map((circuit) =>
      el(
        "div",
        { class: "circuit" },
        el(
          "div",
          { class: "circuit-head" },
          el("h3", { text: circuit.name }),
          el("span", { class: "rounds", text: `× ${plural(circuit.rounds, "n_rounds")}` }),
        ),
        el("p", {
          class: "muted small",
          text: [
            circuit.rest_between_exercises && t("rest_between_exercises", { d: duration(circuit.rest_between_exercises) }),
            circuit.rounds > 1 && circuit.rest_between_rounds && t("rest_between_rounds", { d: duration(circuit.rest_between_rounds) }),
          ]
            .filter(Boolean)
            .join(" · "),
        }),
        circuit.notes && el("p", { class: "small", text: circuit.notes }),
        el(
          "ol",
          { class: "exercises" },
          circuit.exercises.map((e) =>
            el(
              "li",
              {
                class: "tappable",
                role: "button",
                tabindex: "0",
                "aria-label": t("see_exercise", { name: e.name }),
                onclick: () => openExerciseSheet(e),
                onkeydown: (event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    openExerciseSheet(e);
                  }
                },
              },
              el(
                "span",
                { class: "what" },
                el("strong", { text: e.name }),
                el("span", { class: "how", text: [amount(e), e.load].filter(Boolean).join(" · ") }),
                e.instructions && el("span", { class: "cue", text: e.instructions }),
              ),
              e.image && el("img", { class: "thumb", src: e.image, alt: "", loading: "lazy" }),
            ),
          ),
        ),
      ),
    ),
    el(
      "button",
      {
        class: "btn primary",
        type: "button",
        onclick: () => {
          haptic();
          unlockAudio();
          store.drop(`run:${guide.id}`);
          location.hash = `#/g/${guide.id}/run/${s}`;
        },
      },
      icon("play"),
      t("start_session"),
    ),
  );
}

function pastSessions(guide, logs) {
  return el(
    "section",
    {},
    el("h2", { text: t("latest_sessions") }),
    el(
      "div",
      { class: "button-pair" },
      el("a", { class: "btn", href: `#/log/new/${encodeURIComponent(guide.id)}`, onclick: () => haptic() }, el("span", { class: "plus", text: "+" }), t("session_done")),
      el("a", { class: "btn", href: "#/history", onclick: () => haptic() }, t("history")),
    ),
    logs.map((log) => {
      const feeling = FEELINGS.find(([value]) => value === log.feeling);
      const rated = log.circuits.flatMap((c) => c.exercises).filter((e) => (e.efforts || []).length);
      return el(
        "a",
        { class: "card log-item", href: `#/log/${log.id}`, onclick: () => haptic() },
        el(
          "div",
          { class: "top" },
          el("strong", { text: `${when(log.started_at || log.logged_at)}` }),
          feeling && el("span", { class: "face", title: feeling[2], text: feeling[1] }),
        ),
        el("div", {
          class: "muted small",
          text: [
            log.session,
            log.duration_seconds && duration(log.duration_seconds),
            ...log.circuits.map((c) => `${c.name} ${c.rounds_done ?? "?"}/${c.rounds_planned ?? "?"}`),
          ]
            .filter(Boolean)
            .join(" · "),
        }),
        rated.map((e) =>
          el(
            "div",
            { class: "small" },
            el("span", { text: e.name }),
            el("div", { class: "rpe-dots" }, e.efforts.map(rpeDot)),
            e.efforts
              .filter((f) => f.note)
              .map((f) => el("div", { class: "muted small", text: t("round_note", { n: f.round ?? "?", note: f.note }) })),
          ),
        ),
        log.notes && el("div", { class: "small", text: log.notes }),
      );
    }),
  );
}

// --- The workout player ------------------------------------------------------------------

let player = null;

async function showPlayer(id, sessionIndex) {
  let guide;
  try {
    guide = (await loadGuide(id)).guide;
  } catch {
    render(empty("🔍", t("guide_not_found")));
    return;
  }
  const session = guide.sessions[sessionIndex];
  if (!session) {
    location.hash = `#/g/${id}`;
    return;
  }
  const steps = timeline(session);
  const saved = store.get(`run:${id}`, null);
  const resume = saved && saved.session === sessionIndex && Date.now() - saved.updated < RUN_TTL_MS;
  player = {
    guide,
    session,
    sessionIndex,
    steps,
    index: resume ? Math.min(saved.index, steps.length - 1) : 0,
    done: new Set(resume ? saved.done : []),
    efforts: resume ? saved.efforts || {} : {},
    startedAt: resume ? saved.startedAt : new Date().toISOString(),
    end: null,
    paused: null,
    since: Date.now(),
    lastBeep: null,
  };
  setHeader(
    session.name,
    () => {
      if (confirm(t("confirm_finish"))) finishSession(false);
    },
    { compact: true, label: t("end") },
  );
  keepAwake(true);
  const ring = svg(
    "svg",
    { viewBox: "0 0 120 120", "aria-hidden": "true" },
    svg(
      "defs",
      {},
      svg(
        "linearGradient",
        { id: "ring-gradient", x1: "0", y1: "0", x2: "1", y2: "1" },
        svg("stop", { offset: "0", class: "stop-a" }),
        svg("stop", { offset: "1", class: "stop-b" }),
      ),
    ),
    svg("circle", { class: "track", cx: "60", cy: "60", r: "54" }),
    svg("circle", {
      class: "bar",
      id: "p-ring",
      cx: "60",
      cy: "60",
      r: "54",
      "stroke-dasharray": RING.toFixed(2),
      "stroke-dashoffset": "0",
    }),
  );
  render(
    el(
      "div",
      { class: "player", id: "player" },
      el("div", { class: "top-line" }, el("div", { id: "p-progress" })),
      el("div", { class: "chips", id: "p-chips" }),
      el(
        "div",
        { class: "ring", id: "p-ring-box" },
        ring,
        el(
          "div",
          { class: "inside" },
          el("div", { class: "label", id: "p-label" }),
          el("div", { class: "digits", id: "p-clock", role: "timer" }),
          el("div", { class: "unit", id: "p-unit" }),
          el("div", { class: "elapsed", id: "p-elapsed" }),
        ),
      ),
      el(
        "div",
        { class: "now", id: "p-now" },
        el("div", { class: "name", id: "p-name" }),
        el("div", { class: "chips", id: "p-meta", style: "justify-content:center" }),
        el("div", { class: "cues", id: "p-cues" }),
        el("div", { id: "p-picture" }),
      ),
      el("div", { class: "card up-next", id: "p-next" }),
      el(
        "div",
        { class: "controls" },
        el("button", { type: "button", class: "ctl", "aria-label": t("previous_step"), onclick: () => move(-1) }, icon("prev")),
        el("button", { type: "button", class: "ctl main", id: "p-main", onclick: mainAction }),
        el("button", { type: "button", class: "ctl", "aria-label": t("next_step"), onclick: () => move(1) }, icon("next")),
      ),
    ),
  );
  document.body.classList.add("playing");
  enter(player.index, false);
}

function saveRun() {
  store.set(`run:${player.guide.id}`, {
    session: player.sessionIndex,
    index: player.index,
    done: [...player.done],
    efforts: player.efforts,
    startedAt: player.startedAt,
    updated: Date.now(),
  });
}

function exerciseOf(step, p = player) {
  return p.session.circuits[step.circuit].exercises[step.exercise];
}

let PHASES = {};

function enter(index, announce = true) {
  const p = player;
  p.index = index;
  const step = p.steps[index];
  p.end = step.seconds ? Date.now() + step.seconds * 1000 : null;
  p.paused = null;
  p.since = Date.now();
  p.lastBeep = null;
  saveRun();
  sheetStep();
  const circuit = p.session.circuits[step.circuit];
  const working = step.type === "work";
  const upcoming = working ? null : nextWork(p.steps, index);
  const shown = working ? exerciseOf(step) : upcoming ? exerciseOf(upcoming) : null;
  const later = working ? nextWork(p.steps, index) : upcoming && nextWork(p.steps, p.steps.indexOf(upcoming));

  $("#player").dataset.phase = working ? "work" : "rest";
  $("#p-progress").style.width = `${(100 * index) / p.steps.length}%`;
  $("#p-chips").replaceChildren(
    el("span", { class: "chip phase", text: circuit.name }),
    el("span", { class: "chip", text: t("round_of", { n: step.round, total: circuit.rounds }) }),
    el("span", { class: "chip", text: `${step.exercise + 1}/${circuit.exercises.length}` }),
  );
  $("#p-label").textContent = PHASES[step.type];
  const reps = working && !step.seconds ? /^(\d+)\s*(.*)$/.exec(shown.reps || "") : null;
  $("#p-clock").classList.toggle("small", working && !step.seconds && !reps);
  $("#p-unit").textContent = reps ? reps[2] || t("reps") : "";
  $("#p-ring-box").classList.toggle("reps", working && !step.seconds);
  $("#p-ring").style.strokeDashoffset = "0";
  if (working && !step.seconds) $("#p-clock").textContent = reps ? reps[1] : shown.reps || "Go";

  $("#p-name").textContent = working ? shown.name : shown ? shown.name : t("phase_rest");
  $("#p-meta").replaceChildren(
    ...(shown
      ? [
          !working && el("span", { class: "chip rest", text: t("coming_up") }),
          amount(shown) && el("span", { class: "chip", text: amount(shown) }),
          shown.load && el("span", { class: "chip accent", text: shown.load }),
        ].filter(Boolean)
      : []),
  );
  $("#p-cues").textContent = shown ? shown.instructions || "" : "";
  $("#p-picture").replaceChildren(picture(shown && shown.image, shown ? shown.name : "") || "");
  swap($("#p-now"));

  const next = $("#p-next");
  next.hidden = !later && !working;
  next.replaceChildren(
    later
      ? el(
          "div",
          {},
          el("div", { class: "tag", text: t("then") }),
          el("strong", { text: exerciseOf(later).name }),
          el("div", { class: "how", text: [amount(exerciseOf(later)), exerciseOf(later).load].filter(Boolean).join(" · ") }),
        )
      : el("div", {}, el("div", { class: "tag", text: t("last_exercise") }), el("strong", { text: t("finish_strong") })),
  );
  renderMain();

  if (announce) {
    if (working) {
      beep(1046, 240, 1);
      haptic([40, 60, 40]);
      say(`${shown.name}. ${amount(shown)}`);
    } else {
      beep(587, 200, 2);
      haptic(30);
      if (shown) say(t("say_then", { phase: PHASES[step.type], name: shown.name }));
    }
  }
  tickPlayer();
}

function renderMain() {
  const p = player;
  const step = p.steps[p.index];
  const button = $("#p-main");
  if (step.type === "work" && !step.seconds) {
    button.replaceChildren(icon("check"));
    button.setAttribute("aria-label", t("done_next"));
  } else {
    button.replaceChildren(icon(p.paused == null ? "pause" : "play"));
    button.setAttribute("aria-label", p.paused == null ? t("pause") : t("resume"));
  }
}

function mainAction() {
  const step = player.steps[player.index];
  if (step.type === "work" && !step.seconds) move(1);
  else togglePause();
}

function move(delta) {
  const p = player;
  if (!p) return;
  haptic();
  const step = p.steps[p.index];
  if (delta > 0 && step.type === "work") {
    p.done.add(p.index);
    askEffort(p, p.index);
  }
  const target = p.index + delta;
  if (target >= p.steps.length) return finishSession(true);
  if (target < 0) return;
  enter(target);
}

function togglePause() {
  const p = player;
  haptic();
  if (p.paused == null) {
    p.paused = p.end ? remaining(p, Date.now()) : (Date.now() - p.since) / 1000;
  } else {
    if (p.end) p.end = Date.now() + p.paused * 1000;
    else p.since = Date.now() - p.paused * 1000;
    p.paused = null;
  }
  renderMain();
}

function tickPlayer() {
  const p = player;
  if (!p || !document.getElementById("p-clock")) return;
  const step = p.steps[p.index];
  const elapsed = p.paused != null && !p.end ? p.paused : (Date.now() - p.since) / 1000;
  if (!p.end) {
    $("#p-elapsed").textContent = clock(Math.floor(elapsed));
    return;
  }
  $("#p-elapsed").textContent = "";
  const left = remaining(p, Date.now());
  $("#p-clock").textContent = clock(left);
  $("#p-ring").style.strokeDashoffset = (RING * (1 - left / step.seconds)).toFixed(2);
  const second = Math.ceil(left);
  if (p.paused == null && second <= 3 && second > 0 && p.lastBeep !== second) {
    p.lastBeep = second;
    beep(784, 120, 1);
    const box = $("#p-ring-box");
    box.classList.remove("ending");
    void box.offsetWidth;
    box.classList.add("ending");
  }
  if (p.paused == null && left <= 0) move(1);
}

function frame() {
  tickPlayer();
  if (player) requestAnimationFrame(frame);
}

// --- The effort felt after each exercise: a sheet that never holds the session up --------

let sheet = null;

// The rating's controls: the 1 to 10 slider coloured from green to red, quick notes and a
// free note, filling state ({rpe, note}). The sheet holding them loses its "untouched"
// look once the slider is moved.
function ratingControls(state, sheetNode) {
  const value = el("span", { class: "value", text: "–" });
  const word = el("span", { class: "word hint", text: t("slide_to_rate") });
  const note = el("input", {
    type: "text",
    placeholder: t("a_note"),
    maxlength: 200,
    enterkeyhint: "done",
    value: state.note || "",
    oninput: (event) => {
      state.note = event.target.value;
      const parts = state.note.split(", ");
      for (const b of quick.children) b.classList.toggle("on", parts.includes(b.textContent));
    },
  });
  const show = (rpe) => {
    sheetNode.classList.remove("untouched");
    slider.value = rpe;
    const color = `hsl(${effortHue(rpe)} 80% 55%)`;
    value.textContent = rpe;
    value.style.color = color;
    word.textContent = t(`effort_${effortWord(rpe)}`);
    word.className = "word";
    word.style.color = color;
  };
  const setRpe = (rpe) => {
    if (rpe === state.rpe) return;
    state.rpe = rpe;
    show(rpe);
    haptic(8);
  };
  const slider = el("input", {
    type: "range",
    class: "rpe",
    min: 1,
    max: 10,
    step: 1,
    value: state.rpe || 5,
    "aria-label": t("effort_scale"),
    oninput: (event) => setRpe(Number(event.target.value)),
  });
  // A tap anywhere on the scale sets it, and the thumb follows the finger from there.
  const fromPointer = (event) => {
    const box = slider.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (event.clientX - box.left - 17) / (box.width - 34)));
    setRpe(1 + Math.round(ratio * 9));
  };
  slider.addEventListener("pointerdown", (event) => {
    slider.setPointerCapture(event.pointerId);
    fromPointer(event);
  });
  slider.addEventListener("pointermove", (event) => {
    if (slider.hasPointerCapture(event.pointerId)) fromPointer(event);
  });
  const quick = el(
    "div",
    { class: "quick" },
    QUICK_NOTES.map((text) =>
      el("button", {
        type: "button",
        text,
        class: (state.note || "").split(", ").includes(text) ? "on" : "",
        onclick: (event) => {
          haptic();
          const on = event.target.classList.toggle("on");
          const parts = state.note ? state.note.split(", ").filter((x) => x && x !== text) : [];
          if (on) parts.push(text);
          state.note = parts.join(", ");
          note.value = state.note;
        },
      }),
    ),
  );
  if (state.rpe) show(state.rpe);
  return el(
    "div",
    { class: "rating" },
    el("div", { class: "score" }, value, word),
    slider,
    el("div", { class: "scale" }, ["easy", "moderate", "hard", "all_out"].map((k) => el("span", { text: t(`effort_${k}`) }))),
    quick,
    note,
  );
}

// Asks how hard the exercise just done felt. The session goes on underneath; the sheet
// leaves by itself at the end of the next step, keeping a value the slider was moved to.
function askEffort(p, stepIndex) {
  closeSheet(true);
  const step = p.steps[stepIndex];
  const exercise = exerciseOf(step, p);
  const circuit = p.session.circuits[step.circuit];
  const key = `${step.circuit}:${step.exercise}`;
  const state = { rpe: null, note: "" };
  const node = el("div", { class: "sheet untouched", role: "dialog", "aria-label": t("effort_of", { name: exercise.name }) });
  node.append(
    el("div", { class: "handle" }),
    el(
      "div",
      { class: "head" },
      el("h3", { text: t("effort_title", { name: exercise.name }) }),
      el("span", { class: "muted small", text: t("round_of", { n: step.round, total: circuit.rounds }) }),
    ),
    ratingControls(state, node),
    el(
      "div",
      { class: "actions" },
      el("button", { type: "button", class: "btn", text: t("skip"), onclick: () => closeSheet(false) }),
      el(
        "button",
        {
          type: "button",
          class: "btn primary",
          onclick: () => {
            if (state.rpe == null && !state.note) return closeSheet(false);
            closeSheet(true);
            toast(t("effort_saved"), 1400);
          },
        },
        icon("check"),
        t("rate"),
      ),
    ),
  );
  sheet = {
    node,
    // enter() of the next step counts one; the one after closes the sheet.
    steps: 2,
    save: () => {
      if (state.rpe == null && !state.note.trim()) return;
      const list = (p.efforts[key] || []).filter((e) => e.round !== step.round);
      list.push({ round: step.round, rpe: state.rpe, note: state.note.trim() });
      p.efforts[key] = list;
      if (player === p) saveRun();
    },
  };
  $("#sheet-layer").replaceChildren(node);
}

function closeSheet(save) {
  if (!sheet) return;
  const { node } = sheet;
  if (save) sheet.save();
  sheet = null;
  node.classList.add("out");
  setTimeout(() => node.remove(), 300);
}

function sheetStep() {
  if (sheet && --sheet.steps <= 0) closeSheet(true);
}

// --- The end of a session ----------------------------------------------------------------

function finishSession(completed) {
  const p = player;
  if (!p) return;
  if (completed) {
    beep(1046, 200, 3);
    haptic([60, 80, 60, 80, 160]);
    say(t("say_well_done"));
  }
  player = null;
  document.body.classList.remove("playing");
  keepAwake(false);
  const draft = draftLog(p.session, p.steps, p.done, p.efforts);
  const finishedAt = new Date();
  const seconds = Math.round((finishedAt - new Date(p.startedAt)) / 1000);
  let feeling = null;
  const feelingButtons = FEELINGS.map(([value, face, label]) =>
    el(
      "button",
      {
        type: "button",
        "aria-label": label,
        onclick: (event) => {
          haptic();
          feeling = value;
          const chosen = event.currentTarget;
          for (const b of chosen.parentNode.children) b.classList.toggle("on", b === chosen);
        },
      },
      face,
      el("span", { text: label }),
    ),
  );
  const fields = draft.circuits.map((circuit) => ({
    rounds: circuit.rounds_done,
    exercises: circuit.exercises.map((e) => ({
      reps: el("input", { type: "text", value: e.reps, placeholder: t("reps_field"), "aria-label": t("reps_of", { name: e.name }) }),
      load: el("input", { type: "text", value: e.load, placeholder: t("load"), "aria-label": t("load_of", { name: e.name }) }),
      done: el("input", { type: "checkbox", checked: true, "aria-label": t("exercise_done", { name: e.name }) }),
    })),
  }));
  const roundsField = (circuit, c) => {
    const output = el("output", { text: fields[c].rounds });
    const change = (delta) => {
      haptic();
      fields[c].rounds = Math.min(circuit.rounds_planned, Math.max(0, fields[c].rounds + delta));
      output.textContent = fields[c].rounds;
    };
    return el(
      "div",
      { class: "stepper-field" },
      el("span", { text: t("rounds_done_of", { n: circuit.rounds_planned }) }),
      el(
        "div",
        { class: "control" },
        el("button", { type: "button", "aria-label": t("one_round_less"), text: "−", onclick: () => change(-1) }),
        output,
        el("button", { type: "button", "aria-label": t("one_round_more"), text: "+", onclick: () => change(1) }),
      ),
    );
  };
  const notes = el("textarea", { rows: 3, placeholder: t("notes_placeholder") });
  const save = async (keep) => {
    haptic();
    closeSheet(true);
    store.drop(`run:${p.guide.id}`);
    if (keep) {
      const efforts = draftLog(p.session, p.steps, p.done, p.efforts);
      await sendLog(p.guide.id, {
        session: draft.session,
        started_at: p.startedAt,
        finished_at: finishedAt.toISOString(),
        duration_seconds: seconds,
        completed,
        feeling,
        notes: notes.value,
        circuits: draft.circuits.map((circuit, c) => ({
          name: circuit.name,
          rounds_planned: circuit.rounds_planned,
          rounds_done: fields[c].rounds,
          exercises: circuit.exercises.map((e, i) => ({
            name: e.name,
            reps: fields[c].exercises[i].reps.value,
            load: fields[c].exercises[i].load.value,
            done: fields[c].exercises[i].done.checked,
            efforts: efforts.circuits[c].exercises[i].efforts,
          })),
        })),
      });
    }
    location.hash = `#/g/${p.guide.id}`;
  };
  setHeader(t("report"), null, { compact: true });
  render(
    el("div", { class: "kicker", text: completed ? t("session_finished") : t("session_stopped") }),
    el("h1", { class: "large-title", text: completed ? t("well_done") : t("report") }),
    el(
      "div",
      { class: "chips" },
      el("span", { class: "chip accent", text: `⏱ ${duration(seconds)}` }),
      el("span", { class: "chip", text: p.session.name }),
    ),
    draft.circuits.map((circuit, c) =>
      el(
        "section",
        { class: "card" },
        el("h3", { text: circuit.name }),
        roundsField(circuit, c),
        circuit.exercises.map((e, i) =>
          el(
            "div",
            { class: "exercise-log" },
            el(
              "label",
              { class: "title" },
              fields[c].exercises[i].done,
              el("strong", { text: e.name }),
              e.efforts.length > 0 && el("span", { class: "rpe-dots" }, e.efforts.map(rpeDot)),
            ),
            el("div", { class: "pair" }, fields[c].exercises[i].reps, fields[c].exercises[i].load),
          ),
        ),
      ),
    ),
    el("h2", { text: t("overall_feeling") }),
    el("div", { class: "segmented" }, feelingButtons),
    el("h2", { text: t("notes") }),
    notes,
    el("button", { class: "btn primary", type: "button", onclick: () => save(true) }, icon("check"), t("save")),
    el("button", { class: "btn quiet", type: "button", text: t("dont_save"), onclick: () => save(false) }),
  );
}

async function sendLog(guideId, log) {
  try {
    await api(`guides/${encodeURIComponent(guideId)}/logs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(log),
    });
    toast(t("session_saved"));
  } catch {
    store.set("pending-logs", [...store.get("pending-logs", []), { guideId, log }]);
    toast(t("session_kept_offline"));
  }
}

async function sendPendingLogs() {
  const pending = store.get("pending-logs", []);
  if (!pending.length) return;
  const left = [];
  for (const item of pending) {
    try {
      await api(`guides/${encodeURIComponent(item.guideId)}/logs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.log),
      });
    } catch {
      left.push(item);
    }
  }
  store.set("pending-logs", left);
}

// --- Recipes and other step-by-step guides ------------------------------------------------

function ingredientList(guide) {
  const key = `check:${guide.id}`;
  const checked = new Set(store.get(key, []));
  const groups = new Map();
  guide.ingredients.forEach((item, i) => {
    const group = item.group || "";
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push([item, i]);
  });
  return el(
    "section",
    { class: "card" },
    el("h2", { style: "margin-top:0", text: guide.kind === "recipe" ? t("ingredients") : t("material") }),
    [...groups].map(([group, items]) => [
      group && el("div", { class: "group-title", text: group }),
      el(
        "ul",
        { class: "checklist" },
        items.map(([item, i]) =>
          el(
            "li",
            {},
            el(
              "label",
              {},
              el("input", {
                type: "checkbox",
                checked: checked.has(i),
                onchange: (event) => {
                  haptic();
                  if (event.target.checked) checked.add(i);
                  else checked.delete(i);
                  store.set(key, [...checked]);
                },
              }),
              el("span", { class: "item" }, item.quantity && el("span", { class: "qty", text: item.quantity }), item.name),
            ),
          ),
        ),
      ),
    ]),
    el("button", {
      type: "button",
      class: "btn quiet inline",
      text: t("untick_all"),
      onclick: () => {
        store.drop(key);
        for (const box of document.querySelectorAll(".checklist input")) box.checked = false;
      },
    }),
  );
}

function timerButton(guide, step, i) {
  if (!step.timer) return null;
  const label = step.timer_label || step.title || t("step_n", { n: i + 1 });
  return el("button", {
    type: "button",
    class: "timer-button",
    text: `⏱ ${duration(step.timer)} · ${label}`,
    onclick: () => {
      unlockAudio();
      haptic();
      addTimer(guide, `${guide.id}:${i}`, label, step.timer);
    },
  });
}

function stepsPage(guide) {
  const meta = KINDS[guide.kind];
  render(
    el("div", { class: "kicker", text: meta.kicker }),
    el("h1", { class: "large-title", text: guide.title }),
    guide.description && el("p", { class: "lead", text: guide.description }),
    el(
      "div",
      { class: "chips" },
      guide.servings && el("span", { class: "chip", text: `🍽 ${guide.servings}` }),
      guide.duration_minutes > 0 && el("span", { class: "chip", text: `⏱ ${duration(guide.duration_minutes * 60)}` }),
      el("span", { class: "chip rest", text: plural(guide.steps.length, "n_steps") }),
    ),
    el(
      "button",
      {
        class: "btn primary",
        type: "button",
        style: "--accent:#34c759;--accent-2:#00a79d",
        onclick: () => {
          haptic();
          unlockAudio();
          location.hash = `#/g/${guide.id}/steps`;
        },
      },
      icon("play"),
      store.get(`cook:${guide.id}`, null) != null ? t("resume_steps") : t("start_steps"),
    ),
    guide.ingredients.length ? ingredientList(guide) : null,
    el(
      "section",
      { class: "card" },
      el("h2", { style: "margin-top:0", text: t("steps") }),
      el(
        "ol",
        { class: "steps" },
        guide.steps.map((step, i) =>
          el(
            "li",
            {},
            step.title && el("strong", { text: step.title }),
            el("p", { text: step.text }),
            timerButton(guide, step, i),
          ),
        ),
      ),
    ),
  );
}

async function showSteps(id) {
  let guide;
  try {
    guide = (await loadGuide(id)).guide;
  } catch {
    render(empty("🔍", t("guide_not_found")));
    return;
  }
  keepAwake(true);
  const key = `cook:${id}`;
  const show = (i, back = false) => {
    store.set(key, i);
    const step = guide.steps[i];
    const last = i === guide.steps.length - 1;
    setHeader(guide.title, () => (location.hash = `#/g/${id}`), { compact: true, label: KINDS[guide.kind].kicker });
    render(
      el(
        "div",
        { class: "stepper-page" },
        el("div", { class: "step-count", text: t("step_of", { n: i + 1, total: guide.steps.length }) }),
        el("div", { class: "dots" }, guide.steps.map((_, n) => el("i", { class: n <= i ? "on" : "" }))),
        step.title && el("div", { class: "step-title", text: step.title }),
        el("p", { class: "step-text", text: step.text }),
        picture(step.image, step.title || ""),
        timerButton(guide, step, i),
        el(
          "div",
          { class: "step-controls" },
          el(
            "button",
            {
              type: "button",
              class: "btn",
              "aria-label": t("previous_step"),
              disabled: i === 0,
              onclick: () => {
                haptic();
                show(i - 1, true);
              },
            },
            icon("prev"),
          ),
          el(
            "button",
            {
              type: "button",
              class: "btn primary",
              style: "--accent:#34c759;--accent-2:#00a79d",
              onclick: () => {
                haptic();
                if (!last) return show(i + 1);
                store.drop(key);
                keepAwake(false);
                toast(guide.kind === "recipe" ? t("enjoy") : t("all_done"));
                location.hash = `#/g/${id}`;
              },
            },
            last ? icon("check") : null,
            last ? t("finished") : t("next_step"),
          ),
        ),
      ),
    );
    if (back) view.firstChild.classList.add("back");
  };
  show(Math.min(store.get(key, 0), guide.steps.length - 1));
}

// --- Timers, several at once, kept across reloads by their end time ----------------------

let timers = store.get("timers", []);
let ringing = null;

function saveTimers() {
  store.set("timers", timers);
  renderTimers();
}

function addTimer(guide, key, label, seconds) {
  if (timers.some((t) => t.key === key && !t.done)) {
    toast(t("timer_running", { label }));
    return;
  }
  timers.push({ key, label, guide: guide.title, total: seconds, end: Date.now() + seconds * 1000, paused: null, done: false });
  keepAwake(true);
  toast(`⏱ ${label} · ${duration(seconds)}`, 1600);
  saveTimers();
}

function renderTimers() {
  const tray = $("#timers");
  tray.hidden = !timers.length;
  document.body.classList.toggle("with-timers", timers.length > 0);
  tray.replaceChildren(
    ...timers.map((t, i) =>
      el(
        "div",
        { class: `timer${t.done ? " done" : ""}` },
        svg(
          "svg",
          { class: "mini-ring", viewBox: "0 0 40 40" },
          svg("circle", { class: "track", cx: "20", cy: "20", r: "16" }),
          svg("circle", {
            class: "bar",
            id: `timer-ring-${i}`,
            cx: "20",
            cy: "20",
            r: "16",
            "stroke-dasharray": MINI_RING.toFixed(2),
            "stroke-dashoffset": "0",
          }),
        ),
        el("span", { class: "label" }, el("strong", { text: t.label }), el("span", { text: t.guide })),
        el("span", { class: "time", id: `timer-${i}`, text: t.done ? tr("time_up") : clock(remaining(t, Date.now())) }),
        !t.done &&
          el(
            "button",
            {
              type: "button",
              class: "round-icon",
              "aria-label": t.paused == null ? tr("pause") : tr("resume"),
              onclick: () => {
                haptic();
                if (t.paused == null) t.paused = remaining(t, Date.now());
                else {
                  t.end = Date.now() + t.paused * 1000;
                  t.paused = null;
                }
                saveTimers();
              },
            },
            icon(t.paused == null ? "pause" : "play"),
          ),
        el(
          "button",
          {
            type: "button",
            class: "round-icon",
            "aria-label": t.done ? tr("stop_alarm") : tr("cancel"),
            onclick: () => {
              haptic();
              timers.splice(i, 1);
              saveTimers();
              if (!timers.length && !player && !location.hash.endsWith("/steps")) keepAwake(false);
            },
          },
          icon(t.done ? "check" : "close"),
        ),
      ),
    ),
  );
  tickTimers();
}

function tickTimers() {
  let changed = false;
  timers.forEach((t, i) => {
    const ring = document.getElementById(`timer-ring-${i}`);
    if (t.done) {
      if (ring) ring.style.strokeDashoffset = MINI_RING.toFixed(2);
      return;
    }
    const left = remaining(t, Date.now());
    const label = document.getElementById(`timer-${i}`);
    if (label) label.textContent = clock(left);
    if (ring) ring.style.strokeDashoffset = (MINI_RING * (1 - left / t.total)).toFixed(2);
    if (left <= 0) {
      t.done = true;
      changed = true;
      toast(tr("timer_done", { label: t.label }), 6000);
      say(tr("say_timer_done", { label: t.label }));
    }
  });
  if (changed) saveTimers();
  const anyDone = timers.some((t) => t.done);
  if (anyDone && !ringing) {
    const ring = () => {
      beep(988, 220, 3);
      haptic([200, 100, 200]);
    };
    ring();
    ringing = setInterval(ring, 2500);
  } else if (!anyDone && ringing) {
    clearInterval(ringing);
    ringing = null;
  }
}

// --- The food journal ----------------------------------------------------------------------

let MOMENTS = {};
const MOMENT_ICONS = { breakfast: "☕️", lunch: "🍽", snack: "🍎", aperitif: "🥂", dinner: "🌙" };
const MAX_PHOTO_SIDE = 1600;

function dayTitle(day) {
  const today = localDate(new Date());
  if (day === today) return t("today");
  if (day === addDays(today, -1)) return t("yesterday");
  const [y, m, d] = day.split("-").map(Number);
  const text = new Date(y, m - 1, d).toLocaleDateString(LANG, { weekday: "long", day: "numeric", month: "long" });
  return text.charAt(0).toUpperCase() + text.slice(1);
}

// The photo as a JPEG at most MAX_PHOTO_SIDE wide, made on the phone so the upload stays
// small on a gym's or a kitchen's network.
async function shrinkPhoto(file) {
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
  const image = await new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = url;
  });
  const scale = Math.min(1, MAX_PHOTO_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.naturalWidth * scale);
  canvas.height = Math.round(image.naturalHeight * scale);
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.82);
}

// The camera button: the input inside the label opens iOS's own choice (take a photo or
// pick one), and the meal's sheet opens on the photo picked.
function photoButton(onPhoto, cls, ...content) {
  const input = el("input", {
    type: "file",
    accept: "image/*",
    class: "file-input",
    onchange: async (event) => {
      const file = event.target.files[0];
      event.target.value = "";
      if (!file) return;
      try {
        onPhoto(await shrinkPhoto(file));
      } catch {
        toast(t("photo_unreadable"));
      }
    },
  });
  return el("label", { class: cls, onclick: () => haptic() }, input, content);
}

function addButtons(day) {
  return el(
    "div",
    { class: "add-row" },
    photoButton((photo) => openMealSheet(day, photo), "btn primary meal-accent", icon("camera"), t("meal_photo")),
    el(
      "button",
      { type: "button", class: "btn", "aria-label": t("note_without_photo"), onclick: () => openMealSheet(day, null) },
      icon("pencil"),
    ),
  );
}

function meter(label, value, band, unit) {
  // Without a target, the day's value alone.
  if (!Array.isArray(band) || band.length < 2) {
    return el("div", { class: "meter" }, el("div", { class: "meter-head" }, el("span", { text: label }), el("span", {}, el("strong", { text: `${value}` }), ` ${unit}`)));
  }
  const g = gauge(value, band);
  return el(
    "div",
    { class: `meter ${g.state}` },
    el(
      "div",
      { class: "meter-head" },
      el("span", { text: label }),
      el("span", {}, el("strong", { text: `${value}` }), ` / ${band[0]}–${band[1]} ${unit}`),
    ),
    el(
      "div",
      { class: "meter-track" },
      el("div", { class: "meter-band", style: `left:${g.bandFrom}%;width:${g.bandTo - g.bandFrom}%` }),
      el("div", { class: "meter-fill", style: `width:${g.fill}%` }),
    ),
  );
}

function totalsCard(data) {
  const sum = data.totals;
  const pending = data.estimating.length;
  return el(
    "section",
    { class: "card totals" },
    meter(t("protein"), sum.protein_g, data.targets.protein_g, "g"),
    meter(t("energy"), sum.kcal, data.targets.kcal, "kcal"),
    el(
      "div",
      { class: "chips" },
      el("span", { class: "chip", text: t("fat_g", { n: sum.fat_g }) }),
      el("span", { class: "chip", text: t("carbs_g", { n: sum.carbs_g }) }),
    ),
    el("p", {
      class: "muted small",
      text: !sum.meals
        ? t("nothing_that_day")
        : pending
          ? t("estimating_n", { n: pending })
          : sum.estimated === sum.meals
            ? t("estimated_all", { n: sum.meals })
            : t("estimated_some", { n: sum.estimated, total: sum.meals }),
    }),
  );
}

function mealCard(meal, day, estimating) {
  const e = meal.estimate;
  return el(
    "article",
    { class: "card meal" },
    meal.photo &&
      el("img", {
        class: "meal-photo",
        src: `meal-photos/${meal.photo}`,
        alt: meal.text || MOMENTS[meal.moment],
        loading: "lazy",
        onclick: (event) => showPhoto(event.target.src),
      }),
    el(
      "div",
      { class: "meal-head" },
      el("span", { class: "chip meal-chip", text: `${MOMENT_ICONS[meal.moment]} ${MOMENTS[meal.moment]}` }),
      el("span", { class: "muted", text: hm(meal.time) }),
      el(
        "button",
        {
          type: "button",
          class: "round-icon quiet-icon",
          "aria-label": t("edit_meal"),
          onclick: () => {
            haptic();
            openMealSheet(day, null, meal);
          },
        },
        icon("pencil"),
      ),
      el(
        "button",
        {
          type: "button",
          class: "round-icon quiet-icon",
          "aria-label": t("delete_meal"),
          onclick: async () => {
            haptic();
            if (!confirm(t("confirm_delete_meal"))) return;
            try {
              await fetch(`api/meals/${meal.id}`, { method: "DELETE" });
              toast(t("meal_deleted"));
              showMeals(day);
            } catch {
              toast(t("no_network"));
            }
          },
        },
        icon("trash"),
      ),
    ),
    meal.text && el("p", { class: "meal-text", text: meal.text }),
    e &&
      el(
        "div",
        { class: "estimate" },
        el("div", { class: "estimate-tag", text: t("estimate_by") }),
        el(
          "div",
          { class: "chips" },
          el("span", { class: "chip meal-chip", text: t("n_g_protein", { n: e.protein_g }) }),
          el("span", { class: "chip", text: `${e.kcal} kcal` }),
          e.fat_g != null && el("span", { class: "chip", text: t("fat_short", { n: e.fat_g }) }),
          e.carbs_g != null && el("span", { class: "chip", text: t("carbs_short", { n: e.carbs_g }) }),
        ),
        e.comment && el("p", { class: "small", text: e.comment }),
      ),
    !e &&
      estimating &&
      el("div", { class: "estimate" }, el("div", { class: "estimate-tag estimate-busy", text: t("estimating_this") })),
  );
}

// While the assistant estimates a meal in the background, the day is fetched again every few
// seconds and shown again once something changed.
let mealsPoll = null;

function pollMeals(day, data) {
  clearTimeout(mealsPoll);
  if (!data.estimating.length) return;
  const hash = location.hash;
  const started = Date.now();
  const tick = async () => {
    if (location.hash !== hash) return;
    if (mealSheet) {
      mealsPoll = setTimeout(tick, 4000);
      return;
    }
    try {
      const fresh = await api(`meals?date=${day}`);
      if (location.hash !== hash) return;
      if (fresh.estimating.length !== data.estimating.length || fresh.totals.estimated !== data.totals.estimated) {
        showMeals(day);
        return;
      }
    } catch {
      // Offline for a moment: the next tick tries again.
    }
    if (Date.now() - started < 180_000) mealsPoll = setTimeout(tick, 4000);
  };
  mealsPoll = setTimeout(tick, 4000);
}

async function showMeals(day) {
  keepAwake(false);
  setHeader(dayTitle(day), () => (location.hash = ""));
  let data;
  try {
    data = await api(`meals?date=${day}`);
  } catch {
    render(empty("📡", t("journal_offline")));
    return;
  }
  const today = localDate(new Date());
  const go = (target) => {
    haptic();
    location.hash = `#/meals/${target}`;
  };
  render(
    el("div", { class: "kicker", text: t("journal") }),
    el(
      "div",
      { class: "day-nav" },
      el("button", { type: "button", class: "round-icon", "aria-label": t("previous_day"), text: "‹", onclick: () => go(addDays(day, -1)) }),
      el("h1", { class: "large-title", text: dayTitle(day) }),
      el("button", {
        type: "button",
        class: "round-icon",
        "aria-label": t("next_day"),
        text: "›",
        disabled: day >= today,
        onclick: () => go(addDays(day, 1)),
      }),
    ),
    totalsCard(data),
    addButtons(day),
    data.meals.length
      ? data.meals.map((meal) => mealCard(meal, day, data.estimating.includes(meal.id)))
      : el("p", { class: "muted center", text: t("a_photo_is_enough") }),
    data.days.filter((d) => d.date !== day).length > 0 && [
      el("h2", { text: t("previous_days") }),
      data.days
        .filter((d) => d.date !== day)
        .map((d) =>
          el(
            "a",
            { class: "card tile day-tile", href: `#/meals/${d.date}`, onclick: () => haptic() },
            el("span", { class: "body" }, el("strong", { text: dayTitle(d.date) }), el("span", {
              class: "sub",
              text: [
                plural(d.meals, "n_meals"),
                d.estimated && t("n_g_protein", { n: d.protein_g }),
                d.estimated && `${d.kcal} kcal`,
              ]
                .filter(Boolean)
                .join(" · "),
            })),
            el("span", { class: "chevron", text: "›" }),
          ),
        ),
    ],
  );
  pollMeals(day, data);
}

let mealSheet = null;

function closeMealSheet() {
  if (!mealSheet) return;
  const node = mealSheet;
  mealSheet = null;
  node.classList.add("out");
  setTimeout(() => node.remove(), 300);
}

// The meal's sheet: the photo, the moment guessed from the hour, the time, a few words.
// Everything is already filled: Save is the only tap needed. With a meal, the
// sheet changes it instead: its photo is only sent when it was changed or taken off.
function openMealSheet(day, photo, meal = null) {
  closeSheet(true);
  closeMealSheet();
  const now = new Date();
  const state = meal
    ? { photo: meal.photo ? `meal-photos/${meal.photo}` : null, moment: meal.moment, photoChanged: false }
    : { photo, moment: defaultMoment(now.getHours(), now.getMinutes()), photoChanged: true };
  const time = el("input", { type: "time", value: meal ? meal.time : localTime(now), "aria-label": t("time") });
  const text = el("textarea", {
    rows: 2,
    maxlength: 1000,
    placeholder: t("meal_placeholder"),
  });
  if (meal) text.value = meal.text;
  const preview = el("div", { class: "meal-preview" });
  const pick = (label) =>
    photoButton(
      (picked) => {
        state.photo = picked;
        state.photoChanged = true;
        showPreview();
      },
      label ? "btn" : "meal-pick",
      icon("camera"),
      el("span", { text: label || t("add_photo") }),
    );
  const showPreview = () => {
    preview.replaceChildren(
      ...(state.photo
        ? [
            el("img", { src: state.photo, alt: t("meal_photo") }),
            meal &&
              el(
                "div",
                { class: "photo-actions" },
                pick(t("change")),
                el("button", {
                  type: "button",
                  class: "btn",
                  text: t("remove"),
                  onclick: () => {
                    haptic();
                    state.photo = null;
                    state.photoChanged = true;
                    showPreview();
                  },
                }),
              ),
          ].filter(Boolean)
        : [pick()]),
    );
  };
  showPreview();
  const chips = Object.entries(MOMENTS).map(([key, label]) =>
    el("button", {
      type: "button",
      class: key === state.moment ? "on" : "",
      text: `${MOMENT_ICONS[key]} ${label}`,
      onclick: (event) => {
        haptic();
        state.moment = key;
        for (const b of event.currentTarget.parentNode.children) b.classList.toggle("on", b === event.currentTarget);
      },
    }),
  );
  const save = el(
    "button",
    {
      type: "button",
      class: "btn primary meal-accent",
      onclick: async () => {
        if (!state.photo && !text.value.trim()) {
          toast(t("photo_or_words"));
          return;
        }
        haptic();
        save.disabled = true;
        const body = { date: meal ? meal.date : day, time: time.value || localTime(new Date()), moment: state.moment, text: text.value };
        if (state.photoChanged) body.photo = state.photo;
        try {
          await api(meal ? `meals/${meal.id}` : "meals", {
            method: meal ? "PUT" : "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
          closeMealSheet();
          toast(meal ? t("meal_changed") : t("meal_noted"));
          route();
        } catch {
          save.disabled = false;
          toast(t("no_network_wait"));
        }
      },
    },
    icon("check"),
    t("save"),
  );
  const node = el(
    "div",
    { class: "meal-layer" },
    el("div", { class: "scrim", onclick: closeMealSheet }),
    el(
      "div",
      { class: "sheet meal-sheet", role: "dialog", "aria-label": t("note_a_meal") },
      el("div", { class: "handle" }),
      el(
        "div",
        { class: "head" },
        el("h3", { text: meal ? t("edit_the_meal") : day === localDate(now) ? t("new_meal") : t("meal_of", { day: dayTitle(day) }) }),
        time,
      ),
      preview,
      el("div", { class: "quick moments" }, chips),
      text,
      el("div", { class: "actions" }, el("button", { type: "button", class: "btn", text: t("cancel"), onclick: closeMealSheet }), save),
    ),
  );
  mealSheet = node;
  document.body.append(node);
}

function showPhoto(src) {
  const viewer = el("div", { class: "viewer", onclick: () => viewer.remove() }, el("img", { src, alt: "" }));
  document.body.append(viewer);
}

// --- The workout history -------------------------------------------------------------------

let SOURCES = {};
let WEEKDAY_LETTERS = [];

function shortDay(day) {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(LANG, { weekday: "short", day: "numeric", month: "short" });
}

function weekTitle(start) {
  const today = localDate(new Date());
  if (start === weekStart(today)) return t("this_week");
  if (start === addDays(weekStart(today), -7)) return t("last_week");
  const [y, m, d] = start.split("-").map(Number);
  return t("week_of", { day: new Date(y, m - 1, d).toLocaleDateString(LANG, { day: "numeric", month: "short" }) });
}

// Each round of an exercise as a coloured pill: its effort, or a faint one when not rated.
function effortPills(exercise, rounds, onTap) {
  return el(
    "div",
    { class: "round-efforts" },
    Array.from({ length: rounds }, (_, i) => {
      const round = i + 1;
      const effort = (exercise.efforts || []).find((e) => e.round === round);
      const rated = effort && effort.rpe;
      return el(
        onTap ? "button" : "span",
        {
          type: onTap ? "button" : null,
          class: `effort-pill${effort ? " set" : ""}`,
          style: rated ? `--hue:${effortHue(effort.rpe)}` : null,
          "aria-label": effort ? t("round_rated", { n: round, effort: [rated && effort.rpe, effort.note].filter(Boolean).join(", ") }) : t("round_not_rated", { n: round }),
          onclick: onTap ? () => onTap(round, effort) : null,
        },
        el("span", { class: "round-tag", text: t("round_short", { n: round }) }),
        el("strong", { text: rated ? effort.rpe : effort ? "✎" : onTap ? "+" : "–" }),
      );
    }),
  );
}

function historyCard() {
  return el(
    "a",
    { class: "card tile history-tile", href: "#/history", onclick: () => haptic() },
    el("span", { class: "badge", text: "📈" }),
    el("span", { class: "body" }, el("strong", { text: t("session_history") }), el("span", { class: "sub", text: t("session_history_sub") })),
    el("span", { class: "chevron", text: "›" }),
  );
}

function logCard(log) {
  const feeling = FEELINGS.find(([value]) => value === log.feeling);
  return el(
    "a",
    { class: "card log-card", href: `#/log/${log.id}`, onclick: () => haptic() },
    el(
      "div",
      { class: "log-head" },
      el(
        "div",
        { class: "body" },
        el("strong", { text: log.guide_title || t("session") }),
        el("span", {
          class: "sub",
          text: [`${shortDay(log.day)} · ${hm(log.time)}`, log.session].filter(Boolean).join(" · "),
        }),
      ),
      feeling && el("span", { class: "face", title: feeling[2], text: feeling[1] }),
      el("span", { class: "chevron", text: "›" }),
    ),
    el(
      "div",
      { class: "chips" },
      log.duration_seconds && el("span", { class: "chip accent", text: `⏱ ${duration(log.duration_seconds)}` }),
      feeling && el("span", { class: "chip", text: feeling[2] }),
      SOURCES[log.source] && el("span", { class: "chip quiet-chip", text: SOURCES[log.source] }),
    ),
    log.circuits.map((circuit) =>
      el(
        "div",
        { class: "log-circuit" },
        el(
          "div",
          { class: "circuit-head" },
          el("h3", { text: circuit.name }),
          el("span", {
            class: `rounds${circuit.rounds_done < circuit.rounds_planned ? " short" : ""}`,
            text: t("rounds_ratio", { n: circuit.rounds_done ?? "?", total: circuit.rounds_planned ?? "?" }),
          }),
        ),
        circuit.exercises.map((e) =>
          el(
            "div",
            { class: `log-exercise${e.done === false ? " skipped" : ""}` },
            el("div", { class: "line" }, el("span", { text: e.name }), el("span", { class: "muted", text: [e.reps, e.load].filter(Boolean).join(" · ") })),
            circuit.rounds_done > 0 && (e.efforts || []).length > 0 && effortPills(e, circuit.rounds_done),
            (e.efforts || [])
              .filter((f) => f.note)
              .map((f) => el("div", { class: "muted small", text: t("round_note", { n: f.round ?? "?", note: f.note }) })),
          ),
        ),
      ),
    ),
    log.notes && el("p", { class: "log-notes", text: log.notes }),
  );
}

// The history by day or by week, latest first, with the week's days to jump to.
async function showHistory(mode, day) {
  keepAwake(false);
  const today = localDate(new Date());
  const start = mode === "day" ? day : weekStart(day);
  const end = mode === "day" ? day : addDays(start, 6);
  setHeader(mode === "day" ? dayTitle(day) : weekTitle(start), () => (location.hash = "#/c/workout"), { label: KINDS.workout.title });
  let data;
  try {
    data = await api(`logs?from=${start}&to=${end}`);
  } catch {
    render(empty("📡", t("history_offline")));
    return;
  }
  const go = (hash) => {
    haptic();
    location.hash = hash;
  };
  const step = mode === "day" ? 1 : 7;
  const target = (delta) => `#/history/${mode}/${addDays(day, delta * step)}`;
  const byDay = new Map();
  for (const log of data.logs) {
    if (!byDay.has(log.day)) byDay.set(log.day, []);
    byDay.get(log.day).push(log);
  }
  const seconds = data.logs.reduce((total, log) => total + (log.duration_seconds || 0), 0);
  const days = weekDays(weekStart(day));
  render(
    el("div", { class: "kicker", text: t("session_history") }),
    el(
      "div",
      { class: "seg-control", role: "tablist" },
      [
        ["day", t("day")],
        ["week", t("week")],
      ].map(([key, label]) =>
        el("button", {
          type: "button",
          role: "tab",
          "aria-selected": key === mode ? "true" : "false",
          class: key === mode ? "on" : "",
          text: label,
          onclick: () => key !== mode && go(`#/history/${key}/${key === "day" && mode === "week" ? (byDay.size ? [...byDay.keys()][0] : day) : day}`),
        }),
      ),
    ),
    el(
      "div",
      { class: "day-nav history-nav" },
      el("button", { type: "button", class: "round-icon", "aria-label": mode === "day" ? t("previous_day") : t("previous_week"), text: "‹", onclick: () => go(target(-1)) }),
      el("h1", { class: "large-title", text: mode === "day" ? dayTitle(day) : weekTitle(start) }),
      el("button", {
        type: "button",
        class: "round-icon",
        "aria-label": mode === "day" ? t("next_day") : t("next_week"),
        text: "›",
        disabled: end >= today,
        onclick: () => go(target(1)),
      }),
    ),
    el(
      "div",
      { class: "week-strip" },
      days.map((d, i) =>
        el(
          "a",
          {
            class: `week-day${mode === "day" && d === day ? " on" : ""}${d === today ? " today" : ""}${d > today ? " future" : ""}`,
            href: `#/history/day/${d}`,
            onclick: () => haptic(),
          },
          el("span", { class: "letter", text: WEEKDAY_LETTERS[i] }),
          el("span", { class: "num", text: Number(d.slice(8)) }),
          el("i", { class: mode === "week" && byDay.has(d) ? "dot" : mode === "day" && d === day && byDay.size ? "dot" : "" }),
        ),
      ),
    ),
    data.logs.length > 0 &&
      el(
        "div",
        { class: "chips" },
        el("span", { class: "chip accent", text: plural(data.logs.length, "n_sessions") }),
        seconds > 0 && el("span", { class: "chip", text: `⏱ ${duration(seconds)}` }),
      ),
    el(
      "button",
      { type: "button", class: "btn", onclick: () => go(`#/log/new//${mode === "day" ? day : ""}`) },
      el("span", { class: "plus", text: "+" }),
      t("add_session_done"),
    ),
    data.logs.length
      ? mode === "day"
        ? data.logs.map(logCard)
        : [...byDay.entries()].map(([d, logs]) => [el("h2", { class: "day-head", text: dayTitle(d) }), logs.map(logCard)])
      : el("p", { class: "muted center", text: mode === "day" ? t("no_session_day") : t("no_session_week") }),
    data.weeks.filter((w) => w.start !== weekStart(day)).length > 0 && [
      el("h2", { text: t("previous_weeks") }),
      data.weeks
        .filter((w) => w.start !== weekStart(day))
        .map((w) =>
          el(
            "a",
            { class: "card tile day-tile", href: `#/history/week/${w.start}`, onclick: () => haptic() },
            el("span", { class: "body" }, el("strong", { text: weekTitle(w.start) }), el("span", { class: "sub", text: plural(w.sessions, "n_sessions") })),
            el("span", { class: "chevron", text: "›" }),
          ),
        ),
    ],
  );
}

let layer = null;

function closeLayer() {
  if (!layer) return;
  const node = layer;
  layer = null;
  node.classList.add("out");
  setTimeout(() => node.remove(), 300);
}

// A round's rating afterwards, in the same sheet as during the session.
function openEffortSheet(title, round, effort, onSave) {
  closeLayer();
  const state = { rpe: effort?.rpe || null, note: effort?.note || "" };
  const sheetNode = el("div", { class: `sheet layer-sheet${state.rpe ? "" : " untouched"}`, role: "dialog", "aria-label": t("effort_of", { name: title }) });
  sheetNode.append(
    el("div", { class: "handle" }),
    el("div", { class: "head" }, el("h3", { text: t("effort_title", { name: title }) }), el("span", { class: "muted small", text: t("round_n", { n: round }) })),
    ratingControls(state, sheetNode),
    el(
      "div",
      { class: "actions" },
      effort
        ? el("button", {
            type: "button",
            class: "btn danger",
            text: t("clear"),
            onclick: () => {
              haptic();
              onSave(null, "");
              closeLayer();
            },
          })
        : el("button", { type: "button", class: "btn", text: t("cancel"), onclick: closeLayer }),
      el(
        "button",
        {
          type: "button",
          class: "btn primary",
          onclick: () => {
            haptic();
            onSave(state.rpe, state.note);
            closeLayer();
          },
        },
        icon("check"),
        t("rate"),
      ),
    ),
  );
  const node = el("div", { class: "layer" }, el("div", { class: "scrim", onclick: closeLayer }), sheetNode);
  layer = node;
  document.body.append(node);
}

// An exercise as the player shows it, to look at before starting a session.
function openExerciseSheet(exercise) {
  haptic();
  closeLayer();
  const image = picture(exercise.image, exercise.name);
  if (image) {
    image.classList.add("large");
    image.addEventListener("click", () => showPhoto(exercise.image));
  }
  const sheetNode = el(
    "div",
    { class: "sheet layer-sheet exercise-sheet", role: "dialog", "aria-label": exercise.name },
    el("div", { class: "handle" }),
    el("div", { class: "head" }, el("h3", { text: exercise.name })),
    el(
      "div",
      { class: "chips" },
      amount(exercise) && el("span", { class: "chip", text: amount(exercise) }),
      exercise.load && el("span", { class: "chip accent", text: exercise.load }),
      exercise.rest > 0 && el("span", { class: "chip rest", text: t("rest_of", { d: duration(exercise.rest) }) }),
    ),
    image,
    exercise.instructions && el("p", { class: "cues", text: exercise.instructions }),
    el("div", { class: "actions" }, el("button", { type: "button", class: "btn", text: t("close"), onclick: closeLayer })),
  );
  const node = el("div", { class: "layer" }, el("div", { class: "scrim", onclick: closeLayer }), sheetNode);
  layer = node;
  document.body.append(node);
}

// One circuit of the form: its rounds done as pills to tap, then each exercise with its
// reps, load and the effort of each round done.
function circuitEditor(circuit) {
  const section = el("section", { class: "card" });
  const refresh = () => {
    section.replaceChildren(...[
      el(
        "div",
        { class: "circuit-head" },
        el("h3", { text: circuit.name }),
        el("span", { class: "rounds", text: t("rounds_ratio", { n: circuit.rounds_done, total: circuit.rounds_planned }) }),
      ),
      el(
        "div",
        { class: "round-picker", role: "group", "aria-label": t("rounds_done_in", { name: circuit.name }) },
        Array.from({ length: circuit.rounds_planned }, (_, i) =>
          el(
            "button",
            {
              type: "button",
              class: i < circuit.rounds_done ? "on" : "",
              "aria-pressed": i < circuit.rounds_done ? "true" : "false",
              onclick: () => {
                haptic();
                circuit.rounds_done = tapRound(circuit.rounds_done, i + 1);
                refresh();
              },
            },
            i < circuit.rounds_done ? icon("check") : null,
            t("round_n", { n: i + 1 }),
          ),
        ),
      ),
      circuit.exercises.map((e) => {
        const done = el("input", {
          type: "checkbox",
          checked: e.done !== false,
          "aria-label": t("exercise_done", { name: e.name }),
          onchange: (event) => (e.done = event.target.checked),
        });
        return el(
          "div",
          { class: "exercise-log" },
          el("label", { class: "title" }, done, el("strong", { text: e.name })),
          el(
            "div",
            { class: "pair" },
            el("input", { type: "text", value: e.reps, placeholder: t("reps_field"), "aria-label": t("reps_of", { name: e.name }), oninput: (event) => (e.reps = event.target.value) }),
            el("input", { type: "text", value: e.load, placeholder: t("load"), "aria-label": t("load_of", { name: e.name }), oninput: (event) => (e.load = event.target.value) }),
          ),
          circuit.rounds_done > 0 &&
            effortPills(e, circuit.rounds_done, (round, effort) =>
              openEffortSheet(e.name, round, effort, (rpe, note) => {
                e.efforts = setEffort(e.efforts, round, rpe, note);
                refresh();
              }),
            ),
          (e.efforts || [])
            .filter((f) => f.note && f.round <= circuit.rounds_done)
            .map((f) => el("div", { class: "muted small", text: t("round_note", { n: f.round, note: f.note }) })),
        );
      }),
    ].flat());
  };
  refresh();
  return section;
}

function feelingPicker(form) {
  return el(
    "div",
    { class: "segmented" },
    FEELINGS.map(([value, face, label]) =>
      el(
        "button",
        {
          type: "button",
          "aria-label": label,
          class: form.feeling === value ? "on" : "",
          onclick: (event) => {
            haptic();
            form.feeling = form.feeling === value ? null : value;
            const chosen = event.currentTarget;
            for (const b of chosen.parentNode.children) b.classList.toggle("on", b === chosen && form.feeling === value);
          },
        },
        face,
        el("span", { text: label }),
      ),
    ),
  );
}

// The form of a session done: when, how long, rounds, reps, loads, efforts, feeling, notes.
function logForm(form, { title, kicker, onSave, onDelete }) {
  const date = el("input", { type: "date", value: form.day, max: localDate(new Date()), "aria-label": t("date"), onchange: (event) => (form.day = event.target.value) });
  const time = el("input", { type: "time", value: form.time, "aria-label": t("time"), onchange: (event) => (form.time = event.target.value) });
  const minutes = el("input", {
    type: "number",
    inputmode: "numeric",
    min: 1,
    max: 600,
    placeholder: "—",
    value: form.minutes ?? "",
    "aria-label": t("minutes_label"),
    oninput: (event) => (form.minutes = event.target.value ? Number(event.target.value) : null),
  });
  const notes = el("textarea", { rows: 3, maxlength: 2000, placeholder: t("notes_placeholder"), oninput: (event) => (form.notes = event.target.value) });
  notes.value = form.notes || "";
  const save = el(
    "button",
    {
      class: "btn primary",
      type: "button",
      onclick: async () => {
        if (!form.day || !form.time) {
          toast(t("day_and_time"));
          return;
        }
        haptic();
        save.disabled = true;
        if (!(await onSave())) save.disabled = false;
      },
    },
    icon("check"),
    t("save"),
  );
  return [
    el("div", { class: "kicker", text: kicker }),
    el("h1", { class: "large-title", text: title }),
    form.session && el("div", { class: "chips" }, el("span", { class: "chip accent", text: form.session })),
    el(
      "section",
      { class: "card form-rows" },
      el("label", { class: "form-row" }, el("span", { text: t("date") }), date),
      el("label", { class: "form-row" }, el("span", { text: t("time") }), time),
      el("label", { class: "form-row" }, el("span", { text: t("duration") }), el("span", { class: "with-unit" }, minutes, el("span", { class: "muted", text: "min" }))),
    ),
    el("h2", { text: t("circuits") }),
    el("p", { class: "muted small", text: t("circuits_hint") }),
    form.circuits.map(circuitEditor),
    el("h2", { text: t("overall_feeling") }),
    feelingPicker(form),
    el("h2", { text: t("notes") }),
    notes,
    save,
    onDelete &&
      el("button", {
        class: "btn quiet danger",
        type: "button",
        text: t("delete_session"),
        onclick: async () => {
          haptic();
          if (!confirm(t("confirm_delete_session"))) return;
          await onDelete();
        },
      }),
  ];
}

function payload(form) {
  const log = finalLog({ circuits: form.circuits });
  const seconds = form.minutes ? Math.round(form.minutes * 60) : null;
  const start = startedAt(form.day, form.time);
  return {
    session: form.session,
    started_at: start,
    finished_at: seconds ? new Date(new Date(start).getTime() + seconds * 1000).toISOString() : "",
    duration_seconds: seconds,
    completed: log.completed,
    feeling: form.feeling,
    notes: form.notes || "",
    circuits: log.circuits,
  };
}

function formFromLog(log) {
  return {
    session: log.session,
    day: log.day,
    time: log.time,
    minutes: log.duration_seconds ? Math.round(log.duration_seconds / 60) : null,
    feeling: log.feeling,
    notes: log.notes,
    circuits: JSON.parse(JSON.stringify(log.circuits)).map((c) => ({
      ...c,
      rounds_done: c.rounds_done ?? 0,
      rounds_planned: Math.max(c.rounds_planned ?? 1, c.rounds_done ?? 0, 1),
    })),
  };
}

async function showLogEdit(id) {
  keepAwake(false);
  let data;
  try {
    data = await api(`logs/${encodeURIComponent(id)}`);
  } catch {
    setHeader("", () => (location.hash = "#/history"));
    render(empty("🔍", t("session_not_found")));
    return;
  }
  const { log } = data;
  const back = () => (location.hash = `#/history/day/${log.day}`);
  setHeader(log.guide_title, back, { label: t("history") });
  const form = formFromLog(log);
  render(
    logForm(form, {
      title: log.guide_title || t("session"),
      kicker: SOURCES[log.source] || t("source_timer"),
      onSave: async () => {
        try {
          await api(`logs/${encodeURIComponent(id)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload(form)),
          });
        } catch {
          toast(t("no_network_wait"));
          return false;
        }
        toast(t("session_updated"));
        location.hash = `#/history/day/${form.day}`;
        return true;
      },
      onDelete: async () => {
        try {
          const response = await fetch(`api/logs/${encodeURIComponent(id)}`, { method: "DELETE" });
          if (!response.ok && response.status !== 404) throw new Error(`HTTP ${response.status}`);
        } catch {
          toast(t("no_network"));
          return;
        }
        toast(t("session_deleted"));
        back();
      },
    }),
  );
}

// A session done without the player: pick the programme and the session, then the form.
async function showLogNew(guideId, day) {
  keepAwake(false);
  const back = () => (location.hash = day ? `#/history/day/${day}` : "#/history");
  setHeader(t("session_done"), back, { compact: true, label: t("history") });
  let workouts;
  try {
    workouts = (await api("guides")).guides.filter((g) => g.kind === "workout");
  } catch {
    render(empty("📡", t("programmes_offline")));
    return;
  }
  if (!workouts.length) {
    render(empty("🏋️", t("no_programme")));
    return;
  }
  const chosen = workouts.find((g) => g.id === guideId) || workouts[0];
  let guide;
  try {
    guide = (await loadGuide(chosen.id)).guide;
  } catch {
    render(empty("📡", t("programme_offline")));
    return;
  }
  const now = new Date();
  const pick = (s) => {
    const form = { ...formFromLog({ ...plannedLog(guide.sessions[s]), day: day || localDate(now), time: localTime(now) }), session: guide.sessions[s].name };
    const choices = [
      workouts.length > 1 &&
        el(
          "div",
          { class: "quick picker" },
          workouts.map((g) =>
            el("button", {
              type: "button",
              class: g.id === guide.id ? "on" : "",
              text: g.title,
              onclick: () => {
                haptic();
                if (g.id !== guide.id) location.hash = `#/log/new/${encodeURIComponent(g.id)}/${day || ""}`;
              },
            }),
          ),
        ),
      guide.sessions.length > 1 &&
        el(
          "div",
          { class: "quick picker" },
          guide.sessions.map((session, i) =>
            el("button", {
              type: "button",
              class: i === s ? "on" : "",
              text: session.name,
              onclick: () => {
                haptic();
                if (i !== s) pick(i);
              },
            }),
          ),
        ),
    ];
    const [kicker, title, ...rest] = logForm(form, {
      title: guide.title,
      kicker: t("add_session_done"),
      onSave: async () => {
        await sendLog(guide.id, { ...payload(form), source: "later" });
        location.hash = `#/history/day/${form.day}`;
        return true;
      },
    });
    render(kicker, title, choices, rest);
  };
  pick(0);
}

// --- Reminders and handoff notes for the coding sessions --------------------------------

// The notes' own words for the days (the reminders' format), and the user's.
const WEEKDAYS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
let WEEKDAYS_LOCAL = [];
let RUN_STATUS = {};

// A change sent to the server; what went wrong comes back as a sentence to show.
async function send(path, method, body) {
  let response;
  try {
    response = await fetch(`api/${path}`, {
      method,
      cache: "no-store",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error(t("no_network_wait"));
  }
  if (response.ok) return response.status === 204 ? null : response.json();
  let detail = "";
  try {
    detail = (await response.json()).detail || "";
  } catch {}
  if (response.status === 404) throw new Error(t("error_not_found"));
  if (response.status === 409) throw new Error(t("error_runs_alone"));
  if (response.status === 422) throw new Error(t("error_invalid", { detail }));
  throw new Error(t("error_github"));
}

function everyLabel(every) {
  const e = (every || "").toLowerCase().trim();
  if (!e) return "";
  if (e === "day" || e === "daily") return t("every_day");
  if (e.startsWith("weekday")) return t("weekdays_label");
  if (e === "month" || e === "monthly") return t("every_month");
  const n = e.match(/^(\d+)\s*days?$/);
  if (n) return t("every_n_days", { n: n[1] });
  const days = e
    .split(",")
    .map((w) => w.trim().slice(0, 3))
    .filter(Boolean)
    .map((w) => WEEKDAYS_LOCAL[WEEKDAYS_EN.findIndex((d) => d.startsWith(w))])
    .filter(Boolean);
  return days.length ? t("every_weekday", { days: days.join(", ") }) : every;
}

function repeatOptions(day, current) {
  const [y, m, d] = day.split("-").map(Number);
  const i = (new Date(y, m - 1, d).getDay() + 6) % 7;
  const options = [
    ["", t("never")],
    ["day", t("every_day")],
    ["weekday", t("weekdays_label")],
    [WEEKDAYS_EN[i], t("every_weekday", { days: WEEKDAYS_LOCAL[i] || WEEKDAYS_EN[i] })],
    ["month", t("every_month")],
  ];
  if (current && !options.some(([value]) => value === current)) options.push([current, everyLabel(current)]);
  return options;
}

// "2026-11-26" or "2026-11-26 09:00" as the day's name, and its time.
function momentLabel(moment) {
  if (!moment) return "";
  const time = moment.slice(11, 16);
  return [dayTitle(moment.slice(0, 10)), time && hm(time)].filter(Boolean).join(" · ");
}

function noteTile(href, kind, title, sub) {
  return el(
    "a",
    { class: "card tile day-tile", "data-kind": kind, href, onclick: () => haptic() },
    el("span", { class: "body" }, el("strong", { text: title }), el("span", { class: "sub", text: sub })),
    el("span", { class: "chevron", text: "›" }),
  );
}

function fieldLabel(text) {
  return el("span", { class: "field-label", text });
}

async function showReminders() {
  keepAwake(false);
  setHeader(t("reminders"), () => (location.hash = ""));
  let reminders;
  try {
    reminders = (await api("reminders")).reminders;
  } catch {
    render(empty("📡", t("reminders_offline")));
    return;
  }
  const tile = (r) =>
    noteTile(
      `#/reminders/${encodeURIComponent(r.id)}`,
      "reminder",
      r.title,
      [
        momentLabel(r.on),
        everyLabel(r.every),
        r.done === localDate(new Date()) && t("done_today"),
        r.until && t("until_day", { day: dayTitle(r.until).toLowerCase() }),
        r.group,
      ]
        .filter(Boolean)
        .join(" · "),
    );
  const due = reminders.filter((r) => r.due);
  const later = reminders.filter((r) => !r.due && !r.expired);
  const expired = reminders.filter((r) => !r.due && r.expired);
  render(
    el("div", { class: "kicker", text: t("coding_heading") }),
    el("h1", { class: "large-title", text: t("reminders") }),
    el("a", { class: "btn", href: "#/reminders/new", onclick: () => haptic() }, el("span", { class: "plus", text: "+" }), t("new_reminder")),
    !reminders.length && el("p", { class: "muted center", text: t("no_reminders") }),
    due.length > 0 && [el("h2", { text: t("due_now") }), due.map(tile)],
    later.length > 0 && [el("h2", { text: t("coming") }), later.map(tile)],
    expired.length > 0 && [
      el("h2", { text: t("expired") }),
      el("p", { class: "muted small", text: t("expired_hint") }),
      expired.map(tile),
    ],
  );
}

// A reminder's form: a new one when id is null.
async function showReminder(id) {
  keepAwake(false);
  const back = () => (location.hash = "#/reminders");
  setHeader(id ? t("reminder") : t("new_reminder"), back, { compact: true, label: t("reminders") });
  let r = null;
  if (id) {
    try {
      r = (await api(`reminders/${encodeURIComponent(id)}`)).reminder;
    } catch {
      render(empty("🔍", t("reminder_not_found")));
      return;
    }
  }
  const form = {
    title: r?.title || "",
    day: (r?.on || localDate(new Date())).slice(0, 10),
    time: (r?.on || "").slice(11, 16),
    until: r?.until || "",
    every: r?.every || "",
    group: r?.group || "",
    details: r && r.details !== r.title ? r.details : "",
  };
  const title = el("input", { type: "text", maxlength: 200, value: form.title, placeholder: t("reminder_placeholder"), oninput: (e) => (form.title = e.target.value) });
  const repeat = el("select", { "aria-label": t("repeat"), onchange: (e) => (form.every = e.target.value) });
  const fillRepeat = () =>
    repeat.replaceChildren(...repeatOptions(form.day, form.every).map(([value, label]) => el("option", { value, text: label, selected: value === form.every })));
  fillRepeat();
  const until = el("input", { type: "date", value: form.until, min: form.day, "aria-label": t("until"), onchange: (e) => (form.until = e.target.value) });
  const day = el("input", {
    type: "date",
    value: form.day,
    "aria-label": t("start"),
    onchange: (e) => {
      form.day = e.target.value;
      until.min = form.day;
      fillRepeat();
    },
  });
  const time = el("input", { type: "time", value: form.time, "aria-label": t("time"), onchange: (e) => (form.time = e.target.value) });
  const group = el("input", { type: "text", maxlength: 80, value: form.group, placeholder: t("group_placeholder"), oninput: (e) => (form.group = e.target.value) });
  const details = el("textarea", { rows: 6, maxlength: 4000, placeholder: t("details_placeholder"), oninput: (e) => (form.details = e.target.value) });
  details.value = form.details;
  const act = async (button, path, method, body, done) => {
    haptic();
    button.disabled = true;
    try {
      await send(path, method, body);
    } catch (error) {
      button.disabled = false;
      toast(error.message);
      return;
    }
    toast(done);
    back();
  };
  const save = el(
    "button",
    {
      type: "button",
      class: "btn primary",
      onclick: () => {
        if (!form.title.trim() || !form.day) {
          toast(t("title_and_day"));
          return;
        }
        if (form.until && form.until < form.day) {
          toast(t("end_before_start"));
          return;
        }
        const payload = {
          title: form.title,
          on: form.time ? `${form.day} ${form.time}` : form.day,
          until: form.until,
          every: form.every,
          group: form.group,
          details: form.details,
        };
        act(save, id ? `reminders/${encodeURIComponent(id)}` : "reminders", id ? "PUT" : "POST", payload, t("reminder_saved"));
      },
    },
    icon("check"),
    t("save"),
  );
  const closeButton = (label, stop, done, cls = "btn") => {
    const button = el("button", {
      type: "button",
      class: cls,
      text: label,
      onclick: () => {
        if (stop && !confirm(t("confirm_stop_reminder"))) return;
        act(button, `reminders/${encodeURIComponent(id)}/done`, "POST", { stop }, done);
      },
    });
    return button;
  };
  const remove = el("button", {
    type: "button",
    class: "btn quiet danger",
    text: t("delete_reminder"),
    onclick: () => {
      if (!confirm(t("confirm_delete_reminder"))) return;
      act(remove, `reminders/${encodeURIComponent(id)}`, "DELETE", null, t("reminder_deleted"));
    },
  });
  render(
    el("div", { class: "kicker", text: t("coding_reminder") }),
    el("h1", { class: "large-title", text: r ? r.title : t("new_reminder") }),
    r &&
      (r.where || r.machine) &&
      el("div", { class: "chips" }, r.where && el("span", { class: "chip quiet-chip", text: `📁 ${r.where}` }), r.machine && el("span", { class: "chip quiet-chip", text: `💻 ${r.machine}` })),
    fieldLabel(t("title")),
    title,
    el(
      "section",
      { class: "card form-rows" },
      el("label", { class: "form-row" }, el("span", { text: t("start") }), day),
      el("label", { class: "form-row" }, el("span", { text: t("time") }), time),
      el("label", { class: "form-row" }, el("span", { text: t("repeat") }), repeat),
      el("label", { class: "form-row" }, el("span", { text: t("until") }), until),
    ),
    fieldLabel(t("group")),
    group,
    fieldLabel(t("details")),
    details,
    save,
    r && (r.every ? [closeButton(t("done_for_today"), false, t("done_for_today_saved")), closeButton(t("stop_reminder"), true, t("reminder_stopped"), "btn quiet danger")] : closeButton(t("mark_done"), false, t("reminder_done"))),
    r && remove,
  );
}

function handoffSub(h) {
  return [
    momentLabel(h.date),
    h.from && t("from_who", { who: h.from }),
    h.repo,
    h.run && [h.for ? t("runs_on", { where: h.for }) : t("runs_alone"), h.status && (RUN_STATUS[h.status] || h.status)].filter(Boolean).join(" · "),
  ]
    .filter(Boolean)
    .join(" · ");
}

async function showHandoffs() {
  keepAwake(false);
  setHeader(t("handoffs"), () => (location.hash = ""));
  let handoffs;
  try {
    handoffs = (await api("handoffs")).handoffs;
  } catch {
    render(empty("📡", t("handoffs_offline")));
    return;
  }
  render(
    el("div", { class: "kicker", text: t("coding_heading") }),
    el("h1", { class: "large-title", text: t("handoffs") }),
    el("a", { class: "btn", href: "#/handoffs/new", onclick: () => haptic() }, el("span", { class: "plus", text: "+" }), t("new_handoff")),
    handoffs.length
      ? handoffs.map((h) => noteTile(`#/handoffs/${encodeURIComponent(h.id)}`, "handoff", h.title, handoffSub(h)))
      : el("p", { class: "muted center", text: t("no_handoffs") }),
  );
}

function textField(form, key, { rows = 0, max = 200, placeholder = "" } = {}) {
  const field = el(rows ? "textarea" : "input", {
    ...(rows ? { rows } : { type: "text" }),
    maxlength: max,
    placeholder,
    oninput: (e) => (form[key] = e.target.value),
  });
  field.value = form[key] || "";
  return field;
}

// A handoff, changed in place; one that runs by itself on a computer is only shown.
async function showHandoff(id) {
  keepAwake(false);
  const back = () => (location.hash = "#/handoffs");
  setHeader(t("handoff"), back, { compact: true, label: t("handoffs") });
  let h;
  try {
    h = (await api(`handoffs/${encodeURIComponent(id)}`)).handoff;
  } catch {
    render(empty("🔍", t("handoff_not_found")));
    return;
  }
  const form = { title: h.title, body: h.body };
  const act = async (button, method, body, done) => {
    haptic();
    button.disabled = true;
    try {
      await send(`handoffs/${encodeURIComponent(id)}`, method, body);
    } catch (error) {
      button.disabled = false;
      toast(error.message);
      return;
    }
    toast(done);
    back();
  };
  const save = el(
    "button",
    {
      type: "button",
      class: "btn primary",
      onclick: () => {
        if (!form.title.trim() || !form.body.trim()) {
          toast(t("title_and_text"));
          return;
        }
        act(save, "PUT", form, t("handoff_saved"));
      },
    },
    icon("check"),
    t("save"),
  );
  const remove = el("button", {
    type: "button",
    class: "btn quiet danger",
    text: t("delete_handoff"),
    onclick: () => {
      if (!confirm(t("confirm_delete_handoff"))) return;
      act(remove, "DELETE", null, t("handoff_deleted"));
    },
  });
  render(
    el("div", { class: "kicker", text: t("coding_handoff") }),
    el("h1", { class: "large-title", text: h.title }),
    el(
      "div",
      { class: "chips" },
      h.from && el("span", { class: "chip quiet-chip", text: t("from_who", { who: h.from }) }),
      h.date && el("span", { class: "chip quiet-chip", text: momentLabel(h.date) }),
      h.repo && el("span", { class: "chip", text: `📁 ${h.repo}` }),
      h.branch && el("span", { class: "chip", text: `⑂ ${h.branch}` }),
      h.run && el("span", { class: "chip accent", text: [h.for ? t("runs_on", { where: h.for }) : t("runs_alone"), h.status && (RUN_STATUS[h.status] || h.status)].filter(Boolean).join(" · ") }),
    ),
    h.editable
      ? [fieldLabel(t("title")), textField(form, "title"), fieldLabel(t("text")), textField(form, "body", { rows: 16, max: 20000 }), save]
      : [
          el("p", { class: "muted small", text: t("handoff_runs_alone") }),
          el("section", { class: "card note-body", text: h.body }),
        ],
    remove,
  );
}

function showHandoffNew() {
  keepAwake(false);
  const back = () => (location.hash = "#/handoffs");
  setHeader(t("new_handoff"), back, { compact: true, label: t("handoffs") });
  const form = { title: "", repo: "", branch: "", goal: "", where_it_stands: "", next_steps: "" };
  const save = el(
    "button",
    {
      type: "button",
      class: "btn primary",
      onclick: async () => {
        if (!form.title.trim() || !form.goal.trim() || !form.next_steps.trim()) {
          toast(t("handoff_needs"));
          return;
        }
        if (form.repo.trim() && !/^[\w.-]+\/[\w.-]+$/.test(form.repo.trim())) {
          toast(t("repo_format"));
          return;
        }
        haptic();
        save.disabled = true;
        try {
          await send("handoffs", "POST", form);
        } catch (error) {
          save.disabled = false;
          toast(error.message);
          return;
        }
        toast(t("handoff_saved"));
        back();
      },
    },
    icon("check"),
    t("save"),
  );
  render(
    el("div", { class: "kicker", text: t("coding_handoff") }),
    el("h1", { class: "large-title", text: t("new_handoff") }),
    el("p", { class: "muted small", text: t("handoff_hint") }),
    fieldLabel(t("title")),
    textField(form, "title", { placeholder: t("handoff_title_placeholder") }),
    el("div", { class: "pair" }, textField(form, "repo", { max: 140, placeholder: t("repo_placeholder") }), textField(form, "branch", { placeholder: t("branch") })),
    fieldLabel(t("goal")),
    textField(form, "goal", { rows: 3, max: 6000 }),
    fieldLabel(t("where_it_stands")),
    textField(form, "where_it_stands", { rows: 3, max: 6000, placeholder: t("optional") }),
    fieldLabel(t("next_steps")),
    textField(form, "next_steps", { rows: 4, max: 6000 }),
    save,
  );
}

// --- Routing -----------------------------------------------------------------------------

function tick() {
  tickPlayer();
  tickTimers();
}

function route() {
  if (player && !location.hash.includes("/run/")) {
    player = null;
    closeSheet(true);
  }
  closeMealSheet();
  closeLayer();
  document.body.classList.remove("playing");
  const parts = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  let shown;
  if (parts[0] === "c") {
    shown = showCategory(parts[1]);
  } else if (parts[0] === "reminders" && FEATURES.notes) {
    shown = parts[1] ? showReminder(parts[1] === "new" ? null : parts[1]) : showReminders();
  } else if (parts[0] === "handoffs" && FEATURES.notes) {
    shown = parts[1] === "new" ? showHandoffNew() : parts[1] ? showHandoff(parts[1]) : showHandoffs();
  } else if (parts[0] === "meals" && FEATURES.meals) {
    shown = showMeals(parts[1] || localDate(new Date()));
  } else if (parts[0] === "history") {
    const mode = parts[1] === "day" ? "day" : "week";
    shown = showHistory(mode, /^\d{4}-\d{2}-\d{2}$/.test(parts[2] || "") ? parts[2] : localDate(new Date()));
  } else if (parts[0] === "log" && parts[1] === "new") {
    shown = showLogNew(parts[2] || null, /^\d{4}-\d{2}-\d{2}$/.test(parts[3] || "") ? parts[3] : null);
  } else if (parts[0] === "log" && parts[1]) {
    shown = showLogEdit(parts[1]);
  } else if (parts[0] === "g" && parts[1]) {
    if (parts[2] === "run") shown = showPlayer(parts[1], Number(parts[3]) || 0).then(() => requestAnimationFrame(frame));
    else if (parts[2] === "steps") shown = showSteps(parts[1]);
    else shown = showGuide(parts[1]);
  } else {
    shown = showHome();
  }
  return shown;
}

$("#sound").addEventListener("click", () => {
  soundOn = !soundOn;
  store.set("sound", soundOn);
  unlockAudio();
  haptic();
  renderSoundButton();
});
await loadWords();
window.addEventListener("hashchange", route);
renderSoundButton();
renderTimers();
setInterval(tick, 250);
route();
sendPendingLogs();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
