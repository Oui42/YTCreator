"""Screenshots of source pages for b-roll — Microsoft Edge without a window, driven over DevTools protocol.

Edge ships with Windows (same engine as the program's WebView2) and works in the background, also in dev mode.
Every capture uses a fresh temporary browser profile: no cookies or logins of the user ever reach a page.
Cookie banners: the "reject" button is clicked when found, other overlays are hidden; a page that still
shows little text (paywall, block, error) is reported so it lands on the "do it by hand" list.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageDraw, ImageFilter

from app.services.graphics import source_bar

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 1920, 1080
LOAD_TIMEOUT_S = 25.0
SETTLE_S = 2.0  # late scripts, fonts, lazy images
MIN_TEXT = 300  # less visible text than this → probably a block or paywall
CONTENT_WAIT_S = 8.0
# "checking your browser" pages: the program does not get around them — the shot goes on the manual list
_CHECK_TITLE = re.compile(
    r"just a moment|cierpliwości|attention required|verify you are human|access denied", re.I
)
_PROBE_JS = "({textLen: (document.body ? document.body.innerText : '').length, title: document.title})"

_EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

# Clicks "reject / only necessary" in cookie banners (also in same-origin frames), then hides what still
# covers the page. Words in the languages the program supports for sources.
_CONSENT_JS = r"""
(() => {
  const words = ['odrzuć wszystkie','odrzuć','tylko niezbędne','tylko konieczne','nie zgadzam się',
    'reject all','reject','decline','only necessary','necessary only','refuse','deny',
    'alle ablehnen','ablehnen','nur notwendige','rechazar todo','rechazar','solo necesarias',
    'すべて拒否','拒否'];
  let clicked = false;
  const tryDoc = (doc) => {
    const els = [...doc.querySelectorAll('button, [role=button], a, input[type=button], input[type=submit]')];
    for (const w of words) {
      const el = els.find(e => ((e.innerText || e.value || '').trim().toLowerCase()) === w)
        || els.find(e => ((e.innerText || e.value || '').trim().toLowerCase()).startsWith(w));
      if (el) { el.click(); clicked = true; return; }
    }
  };
  tryDoc(document);
  for (const f of document.querySelectorAll('iframe')) { try { tryDoc(f.contentDocument); } catch (e) {} }
  const hint = /(cookie|consent|gdpr|rodo|privacy|prywatno|zgod|newsletter|subscribe)/i;
  for (const el of document.querySelectorAll('body *')) {
    const st = getComputedStyle(el);
    if (st.position !== 'fixed' && st.position !== 'sticky') continue;
    const id = (el.id + ' ' + el.className + ' ' + (el.getAttribute('aria-label') || '')).toString();
    const text = (el.innerText || '').slice(0, 400);
    if (text.length > 1500) continue;  // a fixed wrapper of the whole page, not a banner
    if (hint.test(id) || hint.test(text)) el.style.setProperty('display', 'none', 'important');
  }
  document.documentElement.style.setProperty('overflow','auto','important');
  document.body && document.body.style.setProperty('overflow','auto','important');
  return clicked;
})()
"""

# Finds the phrase (case and spaces ignored), marks it like a highlighter, scrolls it to the upper third.
_HIGHLIGHT_JS = r"""
((phrase) => {
  const norm = s => s.toLowerCase().replace(/\s+/g, ' ');
  const target = norm(phrase).trim();
  const textLen = (document.body ? document.body.innerText : '').length;
  if (!target) return {found: false, textLen};
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const raw = node.nodeValue;
    const idx = norm(raw).indexOf(target);
    if (idx < 0) continue;
    const el = node.parentElement;
    if (!el || !el.offsetParent) continue;
    const range = document.createRange();
    range.setStart(node, Math.min(idx, raw.length));
    range.setEnd(node, Math.min(idx + target.length, raw.length));
    const mark = document.createElement('mark');
    mark.style.cssText = 'background: rgba(255,225,77,.85); color: inherit; '
      + 'padding: 0 .1em; border-radius: .15em;';
    try { range.surroundContents(mark); } catch (e) { return {found: false, textLen}; }
    const r0 = mark.getBoundingClientRect();
    window.scrollBy(0, r0.top - innerHeight * 0.33);
    const block = mark.closest('p, li, blockquote, h1, h2, h3, td, div') || mark;
    const r = block.getBoundingClientRect();
    return {found: true, textLen, x: r.left, y: r.top, w: r.width, h: r.height};
  }
  const h = document.querySelector('h1');
  if (h) { const r = h.getBoundingClientRect(); window.scrollBy(0, r.top - 120); }
  return {found: false, textLen};
})
"""


def edge_path() -> str | None:
    for p in _EDGE_PATHS:
        if Path(p).is_file():
            return p
    return shutil.which("msedge")


def available() -> bool:
    return edge_path() is not None


@dataclass
class Capture:
    ok: bool
    image: Image.Image | None = None
    found: bool = False  # the highlight phrase was found and marked
    rect: tuple[float, float, float, float] | None = None  # block around the phrase (x, y, w, h)
    reason: str = ""
    title: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class _Cdp:
    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.n = 0
        self.events: list[dict[str, Any]] = []

    async def call(
        self, method: str, params: dict[str, Any] | None = None, limit_s: float = 30.0
    ) -> dict[str, Any]:
        self.n += 1
        my = self.n
        await self.ws.send(json.dumps({"id": my, "method": method, "params": params or {}}))
        async with asyncio.timeout(limit_s):
            while True:
                msg = json.loads(await self.ws.recv())
                if msg.get("id") == my:
                    if "error" in msg:
                        raise RuntimeError(msg["error"].get("message", "CDP error"))
                    result: dict[str, Any] = msg.get("result", {})
                    return result
                if "method" in msg:
                    self.events.append(msg)

    async def wait_event(self, name: str, limit_s: float) -> bool:
        if any(e["method"] == name for e in self.events):
            return True
        try:
            async with asyncio.timeout(limit_s):
                while True:
                    msg = json.loads(await self.ws.recv())
                    if msg.get("method") == name:
                        return True
        except TimeoutError:
            return False


async def capture(url: str, highlight: str = "") -> Capture:
    """Open `url` in a fresh hidden Edge, close consent banners, mark `highlight`, take a 1920×1080 shot."""
    import websockets

    exe = edge_path()
    if exe is None:
        return Capture(False, reason="Nie znalazłem przeglądarki Microsoft Edge.")
    profile = Path(tempfile.mkdtemp(prefix="ytc-shot-"))
    proc = await asyncio.to_thread(
        subprocess.Popen,
        [
            exe,
            "--headless=new",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            f"--window-size={WIDTH},{HEIGHT}",
            "--hide-scrollbars",
            "--mute-audio",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-sync",
            "--lang=pl-PL",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        port_file = profile / "DevToolsActivePort"
        for _ in range(100):
            if port_file.is_file() and port_file.read_text().strip():
                break
            await asyncio.sleep(0.1)
        else:
            return Capture(False, reason="Przeglądarka się nie uruchomiła.")
        port = int(port_file.read_text().splitlines()[0])
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            pages = (await c.get("/json/list")).json()
            page = next((p for p in pages if p.get("type") == "page"), None)
            if page is None:
                page = (await c.put("/json/new?about:blank")).json()
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            cdp = _Cdp(ws)
            await cdp.call("Page.enable")
            await cdp.call(
                "Emulation.setDeviceMetricsOverride",
                {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": False},
            )
            nav = await cdp.call("Page.navigate", {"url": url})
            if nav.get("errorText"):
                return Capture(False, reason=f"Strona się nie otworzyła ({nav['errorText']}).")
            await cdp.wait_event("Page.loadEventFired", LOAD_TIMEOUT_S)
            await asyncio.sleep(SETTLE_S)
            for _ in range(int(CONTENT_WAIT_S / 0.5)):  # pages that build their text late
                probe = await cdp.call("Runtime.evaluate", {"expression": _PROBE_JS, "returnByValue": True})
                state = (probe.get("result") or {}).get("value") or {}
                if int(state.get("textLen") or 0) >= MIN_TEXT and not _CHECK_TITLE.search(
                    state.get("title", "")
                ):
                    break
                await asyncio.sleep(0.5)
            await cdp.call("Runtime.evaluate", {"expression": _CONSENT_JS, "returnByValue": True})
            await asyncio.sleep(0.8)
            await cdp.call("Runtime.evaluate", {"expression": _CONSENT_JS, "returnByValue": True})
            res = await cdp.call(
                "Runtime.evaluate",
                {"expression": f"{_HIGHLIGHT_JS}({json.dumps(highlight)})", "returnByValue": True},
            )
            info: dict[str, Any] = (res.get("result") or {}).get("value") or {}
            title_res = await cdp.call(
                "Runtime.evaluate", {"expression": "document.title", "returnByValue": True}
            )
            title = str((title_res.get("result") or {}).get("value") or "")
            await asyncio.sleep(0.6)
            shot = await cdp.call("Page.captureScreenshot", {"format": "png"})
        img = Image.open(io.BytesIO(base64.b64decode(shot["data"]))).convert("RGB")
        if _CHECK_TITLE.search(title):
            return Capture(
                False, img, reason="Strona sprawdza, czy odwiedza ją człowiek — zrób zrzut ręcznie."
            )
        if int(info.get("textLen") or 0) < MIN_TEXT:
            return Capture(
                False, img, reason="Strona pokazuje mało treści (blokada, logowanie albo płatny dostęp)."
            )
        rect = None
        if info.get("found"):
            rect = (float(info["x"]), float(info["y"]), float(info["w"]), float(info["h"]))
        return Capture(True, img, bool(info.get("found")), rect, title=title)
    except Exception as exc:  # noqa: BLE001 — any browser trouble → "do it by hand"
        log.warning("Zrzut %s: %s", url, exc)
        return Capture(False, reason=f"Nie udało się zrobić zrzutu: {exc}"[:200])
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)


def site_label(url: str, title: str = "") -> str:
    host = urlparse(url).netloc.removeprefix("www.")
    return f"{host} — {title}" if title and len(title) < 70 else host


def compose(cap: Capture, url: str, style: str = "auto") -> Image.Image:
    """Final b-roll frame: the page as is, or (phrase found) a clipping card over the blurred page."""
    assert cap.image is not None
    page = cap.image.convert("RGBA")
    label = site_label(url, cap.title)
    if style == "full" or not (cap.found and cap.rect):
        source_bar(page, label)
        return page
    x, y, w, h = cap.rect
    pad = 40
    box = (max(0, x - pad), max(0, y - pad), min(WIDTH, x + w + pad), min(HEIGHT, y + h + pad))
    if box[2] - box[0] < 500:  # too narrow: widen around the centre
        cx = (box[0] + box[2]) / 2
        box = (max(0, cx - 450), box[1], min(WIDTH, cx + 450), box[3])
    if box[3] - box[1] < 160:
        box = (box[0], max(0, box[1] - 60), box[2], min(HEIGHT, box[3] + 60))
    card = page.crop(tuple(int(v) for v in box))  # type: ignore[arg-type]
    scale = min(1500 / card.width, 760 / card.height, 2.0)
    card = card.resize((int(card.width * scale), int(card.height * scale)), Image.Resampling.LANCZOS)
    bg = page.filter(ImageFilter.GaussianBlur(18))
    shade = Image.new("RGBA", bg.size, (0, 0, 0, 120))
    bg.alpha_composite(shade)
    cx, cy = (WIDTH - card.width) // 2, (HEIGHT - card.height) // 2
    shadow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (cx + 10, cy + 18, cx + card.width + 10, cy + card.height + 18), 18, fill=(0, 0, 0, 170)
    )
    bg.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(16)))
    mask = Image.new("L", card.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, card.width - 1, card.height - 1), 14, fill=255)
    bg.paste(card, (cx, cy), mask)
    source_bar(bg, label)
    return bg
