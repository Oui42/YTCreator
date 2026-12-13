// YTCreator panel for Premiere Pro (UXP). Talks only to the YTCreator program on this computer.
const API = "http://127.0.0.1:8765";
const KINDS = { section: "Sekcja", screen: "Ekran", pace: "Tempo" };
let cuts = [];
let selected = null;

const $ = (id) => document.getElementById(id);

function clock(s) {
  s = Math.max(0, Math.round(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

async function get(path) {
  const res = await fetch(API + path);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function setStatus(text, error) {
  $("status").textContent = text;
  $("status").className = error ? "err" : "muted";
}

async function refresh() {
  try {
    await get("/api/system/health");
    cuts = (await get("/api/roughcuts")).filter((c) => c.status === "done");
    setStatus(`Połączono · montaży: ${cuts.length}`);
  } catch (e) {
    cuts = [];
    setStatus("Nie widzę programu YTCreator — uruchom go i kliknij Odśwież.", true);
  }
  renderCuts();
}

function renderCuts() {
  const box = $("cuts");
  box.innerHTML = "";
  if (!cuts.length) {
    box.textContent = "Brak gotowych montaży. Zrób wstępny montaż w YTCreator (ekran Montaż).";
    $("detail").style.display = "none";
    return;
  }
  for (const c of cuts) {
    const el = document.createElement("div");
    el.className = "cut" + (selected && selected.id === c.id ? " active" : "");
    const st = c.result.stats || {};
    el.innerHTML = "<b></b><span class='muted'></span>";
    el.querySelector("b").textContent = c.script_title || c.source_name;
    el.querySelector("span").textContent = `${clock(st.source_s || 0)} → ${clock(st.timeline_s || 0)} · ${c.source_name}`;
    el.addEventListener("click", () => select(c));
    box.appendChild(el);
  }
}

async function select(cut) {
  selected = cut;
  renderCuts();
  $("detail").style.display = "block";
  $("importMsg").textContent = "";
  const rows = (cut.result.shots || [])
    .map((s) => `<tr><td class="t">${s.approx ? "≈" : ""}${clock(s.t)}</td><td>${KINDS[s.kind] || ""}</td><td></td></tr>`)
    .join("");
  $("shots").innerHTML = rows ? `<table>${rows}</table>` : "<p class='muted'>Brak znaczników.</p>";
  const cells = $("shots").querySelectorAll("tr td:last-child");
  (cut.result.shots || []).forEach((s, i) => (cells[i].textContent = s.text));
  $("scriptText").textContent = "";
  if (cut.script_id) {
    try {
      const d = await get(`/api/scripts/${cut.script_id}`);
      $("scriptText").textContent = d.script.draft_md;
    } catch (e) {
      $("scriptText").textContent = "Nie udało się wczytać scenariusza.";
    }
  } else {
    $("scriptText").textContent = "Ten montaż nie ma przypisanego scenariusza.";
  }
}

async function importCut() {
  if (!selected) return;
  const msg = $("importMsg");
  try {
    const ppro = require("premierepro");
    const project = await ppro.Project.getActiveProject();
    if (!project) {
      msg.textContent = "Najpierw otwórz albo utwórz projekt.";
      return;
    }
    const ok = await project.importFiles([selected.xml_path], true);
    msg.textContent = ok ? "Zaimportowano — sekwencja jest w panelu Projekt." : "Premiere nie przyjął pliku.";
  } catch (e) {
    msg.textContent = "Błąd importu: " + (e && e.message ? e.message : e);
  }
}

$("refresh").addEventListener("click", refresh);
$("import").addEventListener("click", importCut);
$("tabs").addEventListener("change", (e) => {
  const v = e.target.selected;
  $("shots").style.display = v === "shots" ? "block" : "none";
  $("script").style.display = v === "script" ? "block" : "none";
});
refresh();
