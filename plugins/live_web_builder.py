"""
JARVIS Live Web Builder v2 — Viral Blank-Canvas Live Assembler + Real AI Web Studio.

Drop into Mark 60's `plugins/` folder (as `plugins/live_web_builder.py`).
Supports two modes:
  1. Blank-Canvas Reel Mode (default): Starts on a clean blank white browser page,
     sweeps a glowing cyan JARVIS scanline + floating live-code HUD, and builds the
     full interactive website live piece-by-piece right on the blank page.
  2. Split-Screen Studio Mode (press Tab or click Split Studio): Live code editor on
     the left + live render on the right, with AI Edit Live & 9:16 Mobile preview.

Includes an instant built-in 100% functional Swiggy India clone (zero API wait for reels!)
plus full real AI website generation for ANY prompt via Mark 60's `core.gemini`.
"""
from __future__ import annotations

import http.server
import json
import re
import socketserver
import threading
import time
import webbrowser
from pathlib import Path

PLUGIN = {
    "level": "basic",
    "label": "Live Web Builder",
    "name": "live_web_builder",
    "description": (
        "Opens a blank browser page where JARVIS visibly writes code and builds a real, "
        "interactive website clone live (like Swiggy, Netflix, portfolio, etc.) with a "
        "holographic scanline and live code stream. Use mode='demo' for an instant Swiggy "
        "clone reel demonstration, mode='build' for AI-generated websites, or mode='edit' "
        "to modify the currently built page."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "prompt": {
                "type": "STRING",
                "description": "Website to build or edit (e.g. 'Swiggy clone', 'Netflix UI', 'dark portfolio').",
            },
            "mode": {
                "type": "STRING",
                "enum": ["build", "demo", "edit", "open"],
                "description": "'demo' runs the instant interactive Swiggy clone animation on a blank page; 'build' uses AI to code any custom site; 'edit' modifies the current site.",
            },
            "view": {
                "type": "STRING",
                "enum": ["blank", "split"],
                "description": "'blank' for clean full-screen blank-page reel assembly (default); 'split' for side-by-side code + preview.",
            },
            "speed": {
                "type": "STRING",
                "enum": ["cinematic", "fast", "instant"],
                "description": "Live assembly speed (default: cinematic).",
            },
        },
        "required": ["prompt"],
    },
}

_ROOT = Path(__file__).resolve().parent.parent
_OUT_DIR = _ROOT / "generated_sites"

_STATE_LOCK = threading.Lock()
_STATE = {
    "job_id": 0,
    "status": "idle",
    "prompt": "",
    "view": "blank",
    "speed": "cinematic",
    "html": "",
    "saved_path": "",
    "error": "",
    "updated_at": 0.0,
}

_SERVER = None
_SERVER_PORT = 0


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "site").strip().lower()).strip("_")
    return slug[:36] or "site"


def _extract_html(raw: str) -> str:
    if not raw:
        return ""
    s = raw.strip()
    m = re.search(r"```(?:html|htm)?\s*\n(.*?)```", s, re.DOTALL | re.IGNORECASE)
    if m:
        s = m.group(1).strip()
    idx = s.lower().find("<!doctype")
    if idx == -1:
        idx = s.lower().find("<html")
    if idx > 0:
        s = s[idx:]
    end = s.lower().rfind("</html>")
    if end != -1:
        s = s[: end + 7]
    return s.strip()


def _save_site(prompt: str, html: str) -> str:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    folder = _OUT_DIR / f"{_slugify(prompt)}_{int(time.time())}"
    folder.mkdir(parents=True, exist_ok=True)
    out_file = folder / "index.html"
    out_file.write_text(html, encoding="utf-8")
    return str(out_file)


def _ask_llm_for_site(prompt: str, current_html: str = "", edit: bool = False) -> str:
    from core import gemini

    if edit and current_html:
        sys_prompt = (
            "You are JARVIS Web Architect. Modify the existing single-file HTML/CSS/JS website "
            "per the user's edit request. Return ONLY a complete <!DOCTYPE html>...</html> file "
            "with all CSS in <style> and JS in <script>. Every button and interactive feature must work.\n\n"
            f"EDIT REQUEST: {prompt}\n\nCURRENT HTML:\n{current_html[:28000]}"
        )
    else:
        sys_prompt = (
            "You are JARVIS Web Architect. Build a sleek, modern, 100% functional single-file "
            "HTML5 + CSS3 + vanilla JS website for the prompt. Return ONLY <!DOCTYPE html>...</html> "
            "with inline <style> and <script>. Zero external frameworks or broken image links; use "
            "crisp CSS gradients/SVGs, realistic INR pricing where relevant, and working interactive "
            "search, filters, cart/modals. Zero fake buttons.\n\n"
            f"PROMPT: {prompt}"
        )

    raw = gemini.text(sys_prompt, tier=gemini.SMART, timeout_ms=95_000)
    html = _extract_html(raw or "")
    if not html or "<html" not in html.lower():
        raise RuntimeError("AI returned incomplete HTML.")
    return html


def _start_generation(prompt: str, mode: str = "build", view: str = "blank", speed: str = "cinematic", player=None) -> int:
    use_swiggy_preset = (mode == "demo") or (mode == "build" and "swiggy" in prompt.lower() and "ai" not in prompt.lower())

    with _STATE_LOCK:
        _STATE["job_id"] += 1
        jid = _STATE["job_id"]
        prev_html = _STATE["html"] if mode == "edit" else ""
        _STATE["status"] = "generating"
        _STATE["prompt"] = prompt
        _STATE["view"] = view
        _STATE["speed"] = speed
        _STATE["error"] = ""
        if mode != "edit":
            _STATE["html"] = ""
        _STATE["updated_at"] = time.time()

    def _worker():
        try:
            if use_swiggy_preset:
                time.sleep(0.7)  # Brief cinematic pause on blank canvas before beam activates
                html = SWIGGY_CLONE_HTML
            else:
                try:
                    html = _ask_llm_for_site(prompt, current_html=prev_html, edit=(mode == "edit"))
                except Exception:
                    if "swiggy" in prompt.lower():
                        html = SWIGGY_CLONE_HTML
                    else:
                        raise
            saved = _save_site(prompt, html)
            with _STATE_LOCK:
                if _STATE["job_id"] == jid:
                    _STATE["html"] = html
                    _STATE["saved_path"] = saved
                    _STATE["status"] = "ready"
                    _STATE["updated_at"] = time.time()
            if player:
                try:
                    player.write_log(f"JARVIS: Website built live -> {saved}")
                except Exception:
                    pass
        except Exception as exc:
            with _STATE_LOCK:
                if _STATE["job_id"] == jid:
                    _STATE["status"] = "error"
                    _STATE["error"] = str(exc)
                    _STATE["updated_at"] = time.time()

    threading.Thread(target=_worker, daemon=True).start()
    return jid

SWIGGY_CLONE_HTML = '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8" />\n<meta name="viewport" content="width=device-width, initial-scale=1.0" />\n<title>Swiggy — Order Food Online</title>\n<style>\n  :root {\n    --orange: #fc8019;\n    --orange-dark: #e66a06;\n    --ink: #1c1e24;\n    --muted: #686b78;\n    --bg: #ffffff;\n    --soft: #f5f6f8;\n    --line: #e9e9eb;\n    --green: #1ba672;\n  }\n  * { box-sizing: border-box; margin: 0; padding: 0; }\n  body { font-family: \'Segoe UI\', system-ui, -apple-system, sans-serif; color: var(--ink); background: var(--bg); }\n\n  /* Reveal animation for blank-canvas progressive assembly */\n  [data-stage] { opacity: 1; transform: translateY(0); transition: opacity 0.45s ease, transform 0.45s cubic-bezier(.2,.8,.2,1); }\n  body.assembling [data-stage] { opacity: 0; transform: translateY(18px); }\n  body.assembling [data-stage].shown { opacity: 1; transform: translateY(0); }\n\n  header {\n    position: sticky; top: 0; z-index: 40; background: #fff;\n    border-bottom: 1px solid var(--line); box-shadow: 0 4px 20px rgba(0,0,0,0.04);\n  }\n  .nav {\n    max-width: 1180px; margin: 0 auto; padding: 14px 20px;\n    display: flex; align-items: center; gap: 22px; flex-wrap: wrap;\n  }\n  .logo { display: flex; align-items: center; gap: 10px; font-weight: 800; font-size: 21px; color: var(--orange); cursor: pointer; }\n  .logo-badge {\n    width: 38px; height: 38px; border-radius: 12px; background: var(--orange); color: #fff;\n    display: grid; place-items: center; font-weight: 900; font-size: 20px;\n  }\n  .loc { font-size: 13px; color: var(--muted); display: flex; align-items: center; gap: 6px; }\n  .loc b { color: var(--ink); border-bottom: 2px solid var(--ink); padding-bottom: 1px; }\n  .search-box {\n    flex: 1; min-width: 220px; display: flex; align-items: center; gap: 8px;\n    background: var(--soft); border: 1px solid var(--line); border-radius: 12px; padding: 8px 14px;\n  }\n  .search-box input {\n    border: none; background: transparent; outline: none; width: 100%; font-size: 14px; color: var(--ink);\n  }\n  .cart-btn {\n    background: var(--ink); color: #fff; border: none; border-radius: 12px;\n    padding: 10px 16px; font-weight: 700; font-size: 13px; cursor: pointer;\n    display: flex; align-items: center; gap: 8px;\n  }\n  .cart-btn:hover { background: var(--orange); }\n  .badge { background: var(--orange); color: #fff; border-radius: 999px; padding: 2px 8px; font-size: 12px; }\n  .cart-btn:hover .badge { background: #fff; color: var(--orange); }\n\n  main { max-width: 1180px; margin: 0 auto; padding: 24px 20px 80px; }\n\n  .hero {\n    background: linear-gradient(120deg, #ff7a18 0%, #fc8019 48%, #ff9f43 100%);\n    border-radius: 22px; padding: 28px 32px; color: #fff;\n    display: flex; align-items: center; justify-content: space-between; gap: 20px;\n    flex-wrap: wrap; margin-bottom: 28px; box-shadow: 0 14px 30px rgba(252,128,25,0.22);\n  }\n  .hero h1 { font-size: 28px; line-height: 1.2; margin-bottom: 8px; }\n  .hero p { opacity: 0.92; font-size: 14px; }\n  .promo-pill {\n    background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.35);\n    padding: 10px 16px; border-radius: 14px; font-weight: 700; font-size: 13px; backdrop-filter: blur(6px);\n  }\n\n  .sec-title { font-size: 21px; font-weight: 800; margin-bottom: 14px; }\n  .cats { display: flex; gap: 14px; overflow-x: auto; padding-bottom: 8px; margin-bottom: 24px; }\n  .cat {\n    flex: 0 0 auto; display: flex; flex-direction: column; align-items: center; gap: 8px;\n    padding: 12px 16px; border-radius: 16px; border: 1px solid var(--line); background: #fff;\n    cursor: pointer; transition: 0.18s; min-width: 96px;\n  }\n  .cat:hover, .cat.active { border-color: var(--orange); background: #fff5ec; transform: translateY(-2px); }\n  .cat-ico { font-size: 28px; }\n  .cat span { font-size: 13px; font-weight: 600; }\n\n  .filters { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 22px; }\n  .chip {\n    border: 1px solid var(--line); background: #fff; border-radius: 999px;\n    padding: 8px 15px; font-size: 13px; font-weight: 600; color: var(--ink);\n    cursor: pointer; transition: 0.15s;\n  }\n  .chip:hover { border-color: var(--ink); }\n  .chip.active { background: var(--ink); color: #fff; border-color: var(--ink); }\n\n  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 22px; }\n  .card {\n    border-radius: 18px; overflow: hidden; border: 1px solid var(--line); background: #fff;\n    transition: transform 0.2s ease, box-shadow 0.2s ease; display: flex; flex-direction: column;\n  }\n  .card:hover { transform: translateY(-4px); box-shadow: 0 14px 28px rgba(0,0,0,0.08); }\n  .thumb {\n    height: 155px; position: relative; display: flex; align-items: center; justify-content: center;\n    font-size: 54px; color: #fff;\n  }\n  .offer {\n    position: absolute; left: 12px; bottom: 10px; background: rgba(0,0,0,0.72); color: #fff;\n    font-size: 12px; font-weight: 800; padding: 4px 10px; border-radius: 8px; letter-spacing: 0.3px;\n  }\n  .veg-tag {\n    position: absolute; right: 12px; top: 10px; background: #fff; color: var(--green);\n    font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 6px;\n  }\n  .card-body { padding: 14px 16px 16px; display: flex; flex-direction: column; gap: 6px; flex: 1; }\n  .card-title { font-size: 16px; font-weight: 800; }\n  .meta { display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 700; color: var(--ink); }\n  .star { background: var(--green); color: #fff; border-radius: 6px; padding: 2px 6px; font-size: 12px; }\n  .cuisine { font-size: 13px; color: var(--muted); }\n  .card-foot {\n    margin-top: auto; padding-top: 10px; display: flex; align-items: center; justify-content: space-between;\n  }\n  .price { font-size: 15px; font-weight: 800; }\n  .add-btn {\n    border: 1px solid var(--green); color: var(--green); background: #fff;\n    border-radius: 10px; padding: 7px 16px; font-weight: 800; font-size: 13px; cursor: pointer;\n  }\n  .add-btn:hover { background: var(--green); color: #fff; }\n  .qty-ctrl { display: flex; align-items: center; gap: 10px; border: 1px solid var(--green); border-radius: 10px; padding: 4px 10px; color: var(--green); font-weight: 800; }\n  .qty-ctrl button { border: none; background: transparent; color: var(--green); font-size: 16px; font-weight: 900; cursor: pointer; }\n\n  /* Cart Drawer */\n  .drawer-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.45); display: none; justify-content: flex-end; z-index: 80; }\n  .drawer-bg.open { display: flex; }\n  .drawer { width: 390px; max-width: 100%; background: #fff; height: 100%; display: flex; flex-direction: column; padding: 20px; }\n  .drawer-head { display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid var(--line); padding-bottom: 12px; margin-bottom: 14px; }\n  .drawer-items { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }\n  .cart-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px; border: 1px solid var(--line); border-radius: 12px; }\n  .bill { border-top: 1px solid var(--line); padding-top: 12px; margin-top: 12px; display: flex; flex-direction: column; gap: 6px; font-size: 13px; }\n  .bill-row { display: flex; justify-content: space-between; }\n  .bill-total { font-size: 16px; font-weight: 800; padding-top: 6px; border-top: 1px dashed var(--line); }\n  .order-btn {\n    margin-top: 12px; width: 100%; background: var(--green); color: #fff; border: none;\n    border-radius: 12px; padding: 13px; font-size: 15px; font-weight: 800; cursor: pointer;\n  }\n  .order-btn:hover { filter: brightness(1.06); }\n  .toast {\n    position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%);\n    background: var(--ink); color: #fff; padding: 12px 20px; border-radius: 12px;\n    font-weight: 700; font-size: 13px; display: none; z-index: 99; box-shadow: 0 12px 26px rgba(0,0,0,0.28);\n  }\n  .toast.show { display: block; }\n</style>\n</head>\n<body>\n<header data-stage="1">\n  <div class="nav">\n    <div class="logo" onclick="resetFilters()"><div class="logo-badge">S</div>Swiggy</div>\n    <div class="loc">Deliver to <b>Mathura, UP</b> · 25 mins</div>\n    <div class="search-box">\n      <span>🔍</span>\n      <input id="search" placeholder="Search for biryani, pizza, dosa, or restaurants..." oninput="renderGrid()" />\n    </div>\n    <button class="cart-btn" onclick="toggleCart(true)">🛒 Cart <span id="cartBadge" class="badge">0</span></button>\n  </div>\n</header>\n\n<main>\n  <section class="hero" data-stage="2">\n    <div>\n      <h1>Craving something hot &amp; fast?</h1>\n      <p>Flat 50% OFF + Free Delivery on top-rated restaurants near you.</p>\n    </div>\n    <div class="promo-pill">USE CODE: JARVIS50</div>\n  </section>\n\n  <section data-stage="3">\n    <div class="sec-title">What\'s on your mind?</div>\n    <div id="catRow" class="cats"></div>\n  </section>\n\n  <section data-stage="4">\n    <div class="sec-title">Top restaurants near you</div>\n    <div class="filters">\n      <button class="chip" id="fFast" onclick="toggleFilter(\'fast\')">⚡ Fast Delivery (&le; 25m)</button>\n      <button class="chip" id="fRated" onclick="toggleFilter(\'rated\')">★ Ratings 4.3+</button>\n      <button class="chip" id="fVeg" onclick="toggleFilter(\'veg\')">🟢 Pure Veg</button>\n      <button class="chip" id="fBudget" onclick="toggleFilter(\'budget\')">₹ Under ₹250</button>\n      <button class="chip" onclick="resetFilters()">↺ Reset</button>\n    </div>\n    <div id="grid" class="grid"></div>\n  </section>\n</main>\n\n<div id="drawerBg" class="drawer-bg" onclick="if(event.target===this) toggleCart(false)">\n  <div class="drawer">\n    <div class="drawer-head">\n      <h3>Your Order</h3>\n      <button class="chip" onclick="toggleCart(false)">✕ Close</button>\n    </div>\n    <div id="drawerItems" class="drawer-items"></div>\n    <div class="bill">\n      <div class="bill-row"><span>Item Total</span><span id="bSub">₹0</span></div>\n      <div class="bill-row"><span>Delivery Fee</span><span id="bDel">₹29</span></div>\n      <div class="bill-row"><span>GST (5%)</span><span id="bGst">₹0</span></div>\n      <div class="bill-row bill-total"><span>To Pay</span><span id="bTot">₹0</span></div>\n      <button class="order-btn" onclick="placeOrder()">Place Order Now</button>\n    </div>\n  </div>\n</div>\n\n<div id="toast" class="toast"></div>\n\n<script>\n  const CATS = [\n    { id: \'All\', ico: \'🍽️\' }, { id: \'Biryani\', ico: \'🍛\' }, { id: \'Pizza\', ico: \'🍕\' },\n    { id: \'Burgers\', ico: \'🍔\' }, { id: \'South Indian\', ico: \'🥞\' }, { id: \'Chinese\', ico: \'🍜\' },\n    { id: \'Desserts\', ico: \'🍨\' }\n  ];\n  const MENU = [\n    { id: 1, name: \'Behrouz Royal Biryani\', cat: \'Biryani\', rating: 4.6, mins: 24, price: 299, veg: false, offer: \'50% OFF UPTO ₹100\', ico: \'🍛\', bg: \'linear-gradient(135deg,#ff7e5f,#feb47b)\' },\n    { id: 2, name: \'La Pinoz Cheese Pizza\', cat: \'Pizza\', rating: 4.4, mins: 22, price: 239, veg: true, offer: \'FLAT ₹125 OFF\', ico: \'🍕\', bg: \'linear-gradient(135deg,#f85032,#e73827)\' },\n    { id: 3, name: \'Burger Farm Crispy Stack\', cat: \'Burgers\', rating: 4.5, mins: 19, price: 179, veg: true, offer: \'ITEMS AT ₹149\', ico: \'🍔\', bg: \'linear-gradient(135deg,#f7971e,#ffd200)\' },\n    { id: 4, name: \'Sagar Ratna Masala Dosa\', cat: \'South Indian\', rating: 4.7, mins: 20, price: 185, veg: true, offer: \'20% OFF\', ico: \'🥞\', bg: \'linear-gradient(135deg,#11998e,#38ef7d)\' },\n    { id: 5, name: \'Wok Express Hakka Bowl\', cat: \'Chinese\', rating: 4.2, mins: 28, price: 249, veg: true, offer: \'40% OFF UPTO ₹80\', ico: \'🍜\', bg: \'linear-gradient(135deg,#c31432,#240b36)\' },\n    { id: 6, name: \'NIC Belgian Choco Tub\', cat: \'Desserts\', rating: 4.8, mins: 18, price: 210, veg: true, offer: \'FREE DELIVERY\', ico: \'🍨\', bg: \'linear-gradient(135deg,#6a11cb,#2575fc)\' },\n    { id: 7, name: \'Paradise Hyderabadi Dum\', cat: \'Biryani\', rating: 4.5, mins: 29, price: 320, veg: false, offer: \'₹75 OFF\', ico: \'🍲\', bg: \'linear-gradient(135deg,#d38312,#a83279)\' },\n    { id: 8, name: \'Dominos Farmhouse Classic\', cat: \'Pizza\', rating: 4.3, mins: 25, price: 245, veg: true, offer: \'BUY 1 GET 1\', ico: \'🍕\', bg: \'linear-gradient(135deg,#00b4db,#0083b0)\' }\n  ];\n\n  let activeCat = \'All\';\n  const flags = { fast: false, rated: false, veg: false, budget: false };\n  const cart = {};\n\n  function toast(msg) {\n    const t = document.getElementById(\'toast\');\n    t.textContent = msg; t.classList.add(\'show\');\n    clearTimeout(window._tt);\n    window._tt = setTimeout(() => t.classList.remove(\'show\'), 2600);\n  }\n\n  function renderCats() {\n    document.getElementById(\'catRow\').innerHTML = CATS.map(c =>\n      `<button class="cat ${activeCat===c.id?\'active\':\'\'}" onclick="pickCat(\'${c.id}\')">\n         <div class="cat-ico">${c.ico}</div><span>${c.id}</span>\n       </button>`\n    ).join(\'\');\n  }\n\n  function pickCat(id) { activeCat = id; renderCats(); renderGrid(); }\n  function toggleFilter(k) {\n    flags[k] = !flags[k];\n    document.getElementById(\'f\' + k[0].toUpperCase() + k.slice(1)).classList.toggle(\'active\', flags[k]);\n    renderGrid();\n  }\n  function resetFilters() {\n    activeCat = \'All\';\n    Object.keys(flags).forEach(k => {\n      flags[k] = false;\n      document.getElementById(\'f\' + k[0].toUpperCase() + k.slice(1)).classList.remove(\'active\');\n    });\n    document.getElementById(\'search\').value = \'\';\n    renderCats(); renderGrid();\n  }\n\n  function addItem(id, delta) {\n    cart[id] = Math.max(0, (cart[id] || 0) + delta);\n    if (!cart[id]) delete cart[id];\n    renderGrid(); renderCart();\n  }\n\n  function renderGrid() {\n    const q = document.getElementById(\'search\').value.trim().toLowerCase();\n    const list = MENU.filter(m => {\n      if (activeCat !== \'All\' && m.cat !== activeCat) return false;\n      if (flags.fast && m.mins > 25) return false;\n      if (flags.rated && m.rating < 4.3) return false;\n      if (flags.veg && !m.veg) return false;\n      if (flags.budget && m.price > 250) return false;\n      if (q && !m.name.toLowerCase().includes(q) && !m.cat.toLowerCase().includes(q)) return false;\n      return true;\n    });\n    document.getElementById(\'grid\').innerHTML = list.length ? list.map(m => {\n      const qty = cart[m.id] || 0;\n      const btn = qty\n        ? `<div class="qty-ctrl"><button onclick="addItem(${m.id},-1)">−</button><span>${qty}</span><button onclick="addItem(${m.id},1)">+</button></div>`\n        : `<button class="add-btn" onclick="addItem(${m.id},1)">ADD +</button>`;\n      return `<div class="card">\n        <div class="thumb" style="background:${m.bg}">${m.ico}\n          <div class="offer">${m.offer}</div>\n          ${m.veg ? \'<div class="veg-tag">PURE VEG</div>\' : \'\'}\n        </div>\n        <div class="card-body">\n          <div class="card-title">${m.name}</div>\n          <div class="meta"><span class="star">★ ${m.rating}</span><span>· ${m.mins} mins</span></div>\n          <div class="cuisine">${m.cat} · Mathura</div>\n          <div class="card-foot"><span class="price">₹${m.price}</span>${btn}</div>\n        </div>\n      </div>`;\n    }).join(\'\') : \'<p style="color:#686b78;font-weight:600;">No matching restaurants found. Try resetting filters.</p>\';\n  }\n\n  function renderCart() {\n    const entries = Object.entries(cart);\n    const totalCount = entries.reduce((a, [,q]) => a + q, 0);\n    document.getElementById(\'cartBadge\').textContent = totalCount;\n    let sub = 0;\n    document.getElementById(\'drawerItems\').innerHTML = entries.length ? entries.map(([id, q]) => {\n      const m = MENU.find(x => x.id === Number(id));\n      sub += m.price * q;\n      return `<div class="cart-row">\n        <div><div style="font-weight:700;font-size:14px">${m.name}</div><div style="color:#686b78;font-size:12px">₹${m.price} × ${q}</div></div>\n        <div class="qty-ctrl"><button onclick="addItem(${m.id},-1)">−</button><span>${q}</span><button onclick="addItem(${m.id},1)">+</button></div>\n      </div>`;\n    }).join(\'\') : \'<p style="color:#686b78">Your cart is empty. Add delicious food from the menu!</p>\';\n    const del = sub > 0 ? 29 : 0;\n    const gst = Math.round(sub * 0.05);\n    document.getElementById(\'bSub\').textContent = `₹${sub}`;\n    document.getElementById(\'bDel\').textContent = `₹${del}`;\n    document.getElementById(\'bGst\').textContent = `₹${gst}`;\n    document.getElementById(\'bTot\').textContent = `₹${sub + del + gst}`;\n  }\n\n  function toggleCart(open) {\n    document.getElementById(\'drawerBg\').classList.toggle(\'open\', open);\n    renderCart();\n  }\n\n  function placeOrder() {\n    if (!Object.keys(cart).length) { toast(\'Add at least 1 item to your cart first!\'); return; }\n    Object.keys(cart).forEach(k => delete cart[k]);\n    renderGrid(); renderCart(); toggleCart(false);\n    toast(\'🎉 Order confirmed! Arriving in 22 mins.\');\n  }\n\n  // Trigger staged reveal when launched in Reel / Blank-Canvas assembly mode\n  if (window.location.hash === \'#assemble\' || window.name === \'jarvis_assemble\') {\n    document.body.classList.add(\'assembling\');\n    [1,2,3,4].forEach((s, idx) => {\n      setTimeout(() => {\n        document.querySelectorAll(`[data-stage="${s}"]`).forEach(el => el.classList.add(\'shown\'));\n      }, 450 + idx * 650);\n    });\n  }\n\n  renderCats(); renderGrid(); renderCart();\n</script>\n</body>\n</html>\n'
STUDIO_HTML = '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8" />\n<meta name="viewport" content="width=device-width, initial-scale=1.0" />\n<title>JARVIS // LIVE WEB ARCHITECT v2</title>\n<style>\n  :root {\n    --bg: #030712;\n    --panel: #071022;\n    --cyan: #00f0ff;\n    --cyan-dim: rgba(0, 240, 255, 0.28);\n    --cyan-soft: rgba(0, 240, 255, 0.09);\n    --green: #22f59e;\n    --red: #ff4d6d;\n    --text: #e6f6ff;\n    --muted: #7e9bbd;\n  }\n  * { box-sizing: border-box; margin: 0; padding: 0; }\n  html, body { height: 100%; background: #ffffff; color: var(--text); font-family: \'Segoe UI\', system-ui, sans-serif; overflow: hidden; }\n  body.split-mode { background: var(--bg); }\n  .app { display: flex; flex-direction: column; height: 100vh; position: relative; }\n\n  /* Floating Reel-Mode Command Pill (auto-hides cleanly when not hovered) */\n  .reel-pill {\n    position: fixed; top: 12px; right: 14px; z-index: 60;\n    display: flex; align-items: center; gap: 6px; padding: 6px 10px;\n    background: rgba(5, 11, 25, 0.88); border: 1px solid var(--cyan-dim);\n    border-radius: 999px; backdrop-filter: blur(10px);\n    box-shadow: 0 8px 26px rgba(0,0,0,0.35);\n    opacity: 0.25; transition: opacity 0.2s ease;\n  }\n  .reel-pill:hover, .reel-pill.awake { opacity: 1; }\n  .reel-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 10px var(--cyan); animation: blink 1.2s infinite; }\n  @keyframes blink { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }\n\n  /* Topbar (visible in Studio Split Mode) */\n  .topbar {\n    display: none; align-items: center; gap: 8px; padding: 10px 14px;\n    background: linear-gradient(180deg, #09142b 0%, #050b19 100%);\n    border-bottom: 1px solid var(--cyan-dim); flex-wrap: wrap;\n  }\n  body.split-mode .topbar { display: flex; }\n  body.split-mode .reel-pill { display: none; }\n\n  .brand { display: flex; align-items: center; gap: 8px; font-weight: 800; letter-spacing: 1.8px; font-size: 12px; color: var(--cyan); white-space: nowrap; }\n  .prompt-wrap { flex: 1; min-width: 240px; display: flex; gap: 6px; align-items: center; }\n  .prompt-input {\n    flex: 1; background: rgba(2, 6, 16, 0.92); color: var(--text);\n    border: 1px solid rgba(0, 240, 255, 0.3); border-radius: 8px;\n    padding: 7px 11px; font-size: 13px; outline: none;\n  }\n  .prompt-input:focus { border-color: var(--cyan); }\n\n  .btn {\n    background: var(--cyan-soft); color: var(--text);\n    border: 1px solid var(--cyan-dim); border-radius: 8px;\n    padding: 6px 10px; font-size: 12px; font-weight: 600;\n    cursor: pointer; white-space: nowrap;\n  }\n  .btn:hover { border-color: var(--cyan); background: rgba(0, 240, 255, 0.2); color: #fff; }\n  .btn.primary { background: linear-gradient(135deg, #00d4ff, #008cff); color: #020814; border-color: var(--cyan); }\n  .btn.active { background: rgba(0, 240, 255, 0.26); border-color: var(--cyan); color: #fff; }\n  select.btn { background: #071226; }\n\n  /* Workspace */\n  .workspace { flex: 1; display: flex; min-height: 0; position: relative; }\n  .editor-pane {\n    display: none; width: 42%; background: #040814;\n    border-right: 1px solid var(--cyan-dim); flex-direction: column;\n  }\n  body.split-mode .editor-pane { display: flex; }\n  .pane-head {\n    display: flex; align-items: center; justify-content: space-between;\n    padding: 7px 12px; font-size: 11px; letter-spacing: 1.3px;\n    color: var(--cyan); background: var(--panel);\n    border-bottom: 1px solid rgba(0,240,255,0.14);\n  }\n  .code-scroll {\n    flex: 1; overflow: auto; padding: 14px; font-family: Consolas, monospace;\n    font-size: 12px; line-height: 1.5; color: #c9e8ff; white-space: pre-wrap; word-break: break-word;\n  }\n  .cursor { display: inline-block; width: 7px; height: 14px; background: var(--cyan); vertical-align: middle; margin-left: 2px; animation: blink 0.6s infinite; }\n\n  .preview-pane { flex: 1; position: relative; display: flex; align-items: center; justify-content: center; background: #ffffff; }\n  body.split-mode .preview-pane { background: #020611; }\n  iframe#preview { width: 100%; height: 100%; border: none; background: #ffffff; transition: width 0.25s ease; }\n  .preview-pane.mobile { background: #020611; padding: 14px; }\n  .preview-pane.mobile iframe#preview {\n    width: 390px; max-width: 100%; height: 100%; max-height: 760px;\n    border-radius: 26px; border: 2px solid var(--cyan-dim); box-shadow: 0 0 36px rgba(0,240,255,0.22);\n  }\n\n  /* Viral Reel Holographic HUD Overlay (shown on blank page while building!) */\n  .holo-coder {\n    position: fixed; left: 20px; bottom: 20px; width: 390px; max-width: calc(100vw - 40px);\n    background: rgba(4, 10, 24, 0.9); border: 1px solid var(--cyan);\n    border-radius: 16px; padding: 12px 14px; z-index: 55;\n    box-shadow: 0 0 32px rgba(0, 240, 255, 0.25); backdrop-filter: blur(10px);\n    display: none;\n  }\n  .holo-coder.show { display: block; }\n  .holo-head { display: flex; justify-content: space-between; align-items: center; font-size: 11px; letter-spacing: 1.4px; color: var(--cyan); margin-bottom: 8px; font-weight: 700; }\n  .holo-code {\n    height: 112px; overflow: hidden; font-family: Consolas, monospace; font-size: 11.5px;\n    line-height: 1.45; color: #bdf3ff; white-space: pre-wrap; word-break: break-word;\n  }\n  .scanline {\n    position: fixed; left: 0; right: 0; height: 3px; z-index: 54; pointer-events: none;\n    background: linear-gradient(90deg, transparent, var(--cyan), #fff, var(--cyan), transparent);\n    box-shadow: 0 0 18px var(--cyan); display: none;\n    animation: scan 1.6s linear infinite;\n  }\n  .scanline.show { display: block; }\n  @keyframes scan { 0% { top: 0; } 100% { top: 100vh; } }\n</style>\n</head>\n<body>\n<div class="app">\n  <!-- Minimal Hover Pill for Clean Blank-Canvas Reel Recording -->\n  <div id="reelPill" class="reel-pill">\n    <span class="reel-dot"></span>\n    <span id="reelStatus" style="font-size:11px;font-weight:700;color:#00f0ff;letter-spacing:1px;">JARVIS BLANK CANVAS</span>\n    <button class="btn" onclick="triggerSwiggyDemo()">⚡ Swiggy Reel Demo</button>\n    <button class="btn" onclick="toggleSplit(true)">Split Studio</button>\n    <button class="btn" onclick="toggleMobile()">9:16</button>\n    <button class="btn" onclick="replay()">↻ Replay</button>\n  </div>\n\n  <!-- Full Studio Command Bar (Split Mode) -->\n  <div class="topbar">\n    <div class="brand"><span class="reel-dot"></span>JARVIS LIVE ARCHITECT</div>\n    <div class="prompt-wrap">\n      <input id="promptInput" class="prompt-input" placeholder="e.g. Build a Swiggy clone, Netflix UI, or dark cyber portfolio..." />\n      <button class="btn primary" onclick="triggerJob(\'build\')">⚡ AI Build</button>\n      <button class="btn" onclick="triggerJob(\'edit\')">✏️ Edit Live</button>\n      <button class="btn" onclick="triggerSwiggyDemo()">🍔 Instant Swiggy</button>\n    </div>\n    <select id="speedSelect" class="btn">\n      <option value="cinematic">Cinematic Reel</option>\n      <option value="fast">Fast Stream</option>\n      <option value="instant">Instant</option>\n    </select>\n    <button class="btn" onclick="toggleSplit(false)">Blank Reel View</button>\n    <button id="btnMobile" class="btn" onclick="toggleMobile()">9:16 Mobile</button>\n    <button class="btn" onclick="replay()">↻ Replay</button>\n    <button class="btn" onclick="downloadHtml()">⬇ index.html</button>\n  </div>\n\n  <div class="workspace">\n    <div class="editor-pane">\n      <div class="pane-head">\n        <span>LIVE CODE STREAM // index.html</span>\n        <span id="streamTag">STANDBY</span>\n      </div>\n      <div id="codeBox" class="code-scroll"><span id="codeText"></span><span class="cursor"></span></div>\n    </div>\n\n    <div id="previewPane" class="preview-pane">\n      <iframe id="preview" name="jarvis_assemble" sandbox="allow-scripts allow-forms allow-modals allow-same-origin"></iframe>\n    </div>\n  </div>\n</div>\n\n<!-- Holographic scanline & floating live-code overlay for Blank-Canvas Reel Mode -->\n<div id="scanline" class="scanline"></div>\n<div id="holoCoder" class="holo-coder">\n  <div class="holo-head">\n    <span>⚡ JARVIS WRITING CODE LIVE</span>\n    <span id="holoProgress">0%</span>\n  </div>\n  <div id="holoCode" class="holo-code"></div>\n</div>\n\n<script>\n  let lastJobId = -1;\n  let lastStatus = \'\';\n  let fullHtml = \'\';\n  let timer = null;\n  let pos = 0;\n  let lastRender = 0;\n\n  const preview = document.getElementById(\'preview\');\n  const codeBox = document.getElementById(\'codeBox\');\n  const codeText = document.getElementById(\'codeText\');\n  const streamTag = document.getElementById(\'streamTag\');\n  const reelStatus = document.getElementById(\'reelStatus\');\n  const reelPill = document.getElementById(\'reelPill\');\n  const holoCoder = document.getElementById(\'holoCoder\');\n  const holoCode = document.getElementById(\'holoCode\');\n  const holoProgress = document.getElementById(\'holoProgress\');\n  const scanline = document.getElementById(\'scanline\');\n  const promptInput = document.getElementById(\'promptInput\');\n  const speedSelect = document.getElementById(\'speedSelect\');\n\n  function toggleSplit(on) {\n    document.body.classList.toggle(\'split-mode\', on);\n  }\n  function toggleMobile() {\n    const p = document.getElementById(\'previewPane\');\n    const on = p.classList.toggle(\'mobile\');\n    document.getElementById(\'btnMobile\').classList.toggle(\'active\', on);\n  }\n  document.addEventListener(\'keydown\', (e) => {\n    if (e.key === \'Tab\' && document.activeElement !== promptInput) {\n      e.preventDefault();\n      toggleSplit(!document.body.classList.contains(\'split-mode\'));\n    }\n  });\n\n  function stopAnim() { if (timer) { clearInterval(timer); timer = null; } }\n\n  function renderFrame(html, isFinal) {\n    if (isFinal) {\n      preview.srcdoc = html;\n    } else {\n      preview.srcdoc = html.replace(/<script[\\s\\S]*$/i, \'\');\n    }\n  }\n\n  function startAssembly(html) {\n    stopAnim();\n    fullHtml = html;\n    pos = 0;\n    codeText.textContent = \'\';\n    preview.srcdoc = \'<!DOCTYPE html><html><body style="background:#ffffff"></body></html>\';\n\n    const speed = speedSelect.value;\n    if (speed === \'instant\') {\n      codeText.textContent = html;\n      renderFrame(html, true);\n      streamTag.textContent = \'LIVE\';\n      reelStatus.textContent = \'LIVE · READY\';\n      holoCoder.classList.remove(\'show\');\n      scanline.classList.remove(\'show\');\n      return;\n    }\n\n    const isSplit = document.body.classList.contains(\'split-mode\');\n    if (!isSplit) {\n      holoCoder.classList.add(\'show\');\n      scanline.classList.add(\'show\');\n    }\n    const chunk = speed === \'fast\' ? 85 : 32;\n    const renderMs = speed === \'fast\' ? 200 : 280;\n    streamTag.textContent = \'TYPING LIVE…\';\n    reelStatus.textContent = \'BUILDING ON BLANK PAGE…\';\n    lastRender = 0;\n\n    timer = setInterval(() => {\n      pos = Math.min(fullHtml.length, pos + chunk);\n      const slice = fullHtml.slice(0, pos);\n      const pct = Math.round((pos / Math.max(1, fullHtml.length)) * 100);\n      codeText.textContent = slice;\n      codeBox.scrollTop = codeBox.scrollHeight;\n      holoCode.textContent = slice.slice(-520);\n      holoCode.scrollTop = holoCode.scrollHeight;\n      holoProgress.textContent = `${pct}%`;\n\n      const now = performance.now();\n      if (pos >= fullHtml.length) {\n        stopAnim();\n        renderFrame(fullHtml, true);\n        streamTag.textContent = \'COMPLETE\';\n        reelStatus.textContent = \'LIVE · 100% INTERACTIVE\';\n        setTimeout(() => {\n          holoCoder.classList.remove(\'show\');\n          scanline.classList.remove(\'show\');\n        }, 700);\n      } else if (now - lastRender > renderMs && slice.toLowerCase().includes(\'<body\')) {\n        lastRender = now;\n        renderFrame(slice, false);\n      }\n    }, 18);\n  }\n\n  function replay() { if (fullHtml) startAssembly(fullHtml); }\n  function downloadHtml() {\n    if (!fullHtml) return;\n    const a = document.createElement(\'a\');\n    a.href = URL.createObjectURL(new Blob([fullHtml], { type: \'text/html\' }));\n    a.download = \'index.html\';\n    a.click();\n  }\n\n  async function triggerJob(mode) {\n    const p = promptInput.value.trim();\n    if (!p) { promptInput.focus(); return; }\n    await fetch(\'/api/build\', {\n      method: \'POST\',\n      headers: { \'Content-Type\': \'application/json\' },\n      body: JSON.stringify({ prompt: p, mode, speed: speedSelect.value })\n    });\n  }\n\n  async function triggerSwiggyDemo() {\n    await fetch(\'/api/build\', {\n      method: \'POST\',\n      headers: { \'Content-Type\': \'application/json\' },\n      body: JSON.stringify({ prompt: \'Swiggy clone\', mode: \'demo\', speed: speedSelect.value })\n    });\n  }\n\n  promptInput.addEventListener(\'keydown\', (e) => { if (e.key === \'Enter\') triggerJob(\'build\'); });\n\n  async function poll() {\n    try {\n      const s = await (await fetch(\'/api/state\')).json();\n      if (s.job_id !== lastJobId || s.status !== lastStatus) {\n        lastJobId = s.job_id;\n        lastStatus = s.status;\n        if (s.view === \'split\') toggleSplit(true);\n        else if (s.view === \'blank\') toggleSplit(false);\n        if (s.prompt && document.activeElement !== promptInput) promptInput.value = s.prompt;\n        if (s.speed && [\'cinematic\', \'fast\', \'instant\'].includes(s.speed)) speedSelect.value = s.speed;\n\n        if (s.status === \'generating\') {\n          stopAnim();\n          preview.srcdoc = \'<!DOCTYPE html><html><body style="background:#ffffff"></body></html>\';\n          reelStatus.textContent = \'ARCHITECTING CODE…\';\n          streamTag.textContent = \'GENERATING…\';\n          holoCoder.classList.add(\'show\');\n          scanline.classList.add(\'show\');\n          holoProgress.textContent = \'AI…\';\n          holoCode.textContent = `// JARVIS NEURAL ARCHITECT\\n// Target: ${s.prompt}\\n// Initializing blank DOM canvas...\\n// Synthesizing layout, CSS & interactive JS...`;\n        } else if (s.status === \'ready\' && s.html) {\n          startAssembly(s.html);\n        } else if (s.status === \'error\') {\n          stopAnim();\n          reelStatus.textContent = \'ERROR\';\n          holoCoder.classList.add(\'show\');\n          scanline.classList.remove(\'show\');\n          holoCode.textContent = `Build Error: ${s.error}`;\n        }\n      }\n    } catch (e) {}\n  }\n\n  setInterval(poll, 400);\n  poll();\n</script>\n</body>\n</html>\n'


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/?"):
            self._send(200, STUDIO_HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            with _STATE_LOCK:
                payload = json.dumps(_STATE).encode("utf-8")
            self._send(200, payload, "application/json; charset=utf-8")
        else:
            self._send(404, b"Not found", "text/plain")

    def do_POST(self):
        if self.path == "/api/build":
            n = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(n) if n > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                data = {}
            prompt = str(data.get("prompt", "")).strip()
            mode = str(data.get("mode", "build")).strip().lower()
            view = str(data.get("view", _STATE.get("view", "blank"))).strip().lower()
            speed = str(data.get("speed", "cinematic")).strip().lower()
            if not prompt:
                self._send(400, b'{"ok":false,"error":"empty prompt"}', "application/json")
                return
            jid = _start_generation(prompt, mode=mode, view=view, speed=speed)
            self._send(200, json.dumps({"ok": True, "job_id": jid}).encode("utf-8"), "application/json")
        else:
            self._send(404, b"Not found", "text/plain")


class _ReusableServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _ensure_server() -> int:
    global _SERVER, _SERVER_PORT
    if _SERVER is not None and _SERVER_PORT:
        return _SERVER_PORT
    for port in (8765, 8766, 0):
        try:
            srv = _ReusableServer(("127.0.0.1", port), _Handler)
            _SERVER = srv
            _SERVER_PORT = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            return _SERVER_PORT
        except OSError:
            continue
    raise RuntimeError("Could not bind a local port for Live Web Builder.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    prompt = str(parameters.get("prompt", "")).strip()
    mode = str(parameters.get("mode", "build") or "build").strip().lower()
    view = str(parameters.get("view", "blank") or "blank").strip().lower()
    speed = str(parameters.get("speed", "cinematic") or "cinematic").strip().lower()

    try:
        port = _ensure_server()
        url = f"http://127.0.0.1:{port}/"
        if mode != "open" and prompt:
            _start_generation(prompt, mode=mode, view=view, speed=speed, player=player)
        webbrowser.open(url)
        msg = f"Opening a blank canvas in Chrome and building {prompt or 'your website'} live now."
        if player:
            try:
                player.write_log(f"JARVIS: {msg}")
            except Exception:
                pass
        return msg
    except Exception as exc:
        return f"Live Web Builder failed: {exc}"
