"""Jarvis drives the PC like a person would: he looks at the screen, picks what to click or type, does it, looks again, and keeps
going until the job is done ("fill in this form", "turn on dark mode in Settings", "export this project"). Anything that sends,
pays, deletes, posts or installs stops first and asks. Say "stop" at any time, or throw the mouse into a screen corner.

Also here: what the floating head needs (his state, and whether the Jarvis window is showing) and "start with my computer".
server.py calls install(globals()) once.
"""
import base64, io, json, os, re, sys, threading, time

WIN = sys.platform == "win32"
MAX_STEPS, MAX_SECONDS = 25, 240
RISKY = re.compile(r"\b(send|submit|pay|purchase|buy|order|checkout|check out|place order|delete|remove|erase|uninstall|install|format|"
                   r"post|publish|tweet|transfer|withdraw|confirm|sign out|log ?out|shut ?down|restart|reset|unsubscribe|accept)\b", re.I)
CLICKY = {"ButtonControl", "MenuItemControl", "EditControl", "HyperlinkControl", "ListItemControl", "TabItemControl", "CheckBoxControl",
          "RadioButtonControl", "ComboBoxControl", "TreeItemControl", "DataItemControl", "SplitButtonControl", "MenuBarControl",
          "DocumentControl", "SliderControl", "SpinnerControl"}

RUN = {"task": "", "busy": False, "stop": False, "log": [], "pending": None, "ok_risky": False, "steps": 0}

def _dpi_aware():
    if WIN:
        try: import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(2)     # real pixels, so clicks land where the picture says
        except Exception: pass

def _elements(limit=90, budget=1.5):
    """Clickable things in the window in front, with their boxes (Windows UI Automation). Empty elsewhere: the picture alone decides."""
    if not WIN: return []
    try:
        import uiautomation as auto
        win = auto.GetForegroundControl().GetTopLevelControl()
        out, t0 = [], time.time()
        for c, depth in auto.WalkControl(win, maxDepth=14):
            if time.time() - t0 > budget or len(out) >= limit: break
            try:
                if c.ControlTypeName not in CLICKY or c.IsOffscreen or not c.IsEnabled: continue
                r = c.BoundingRectangle
                if r.width() < 6 or r.height() < 6: continue
                out.append({"name": (c.Name or c.AutomationId or "")[:50], "type": c.ControlTypeName.replace("Control", ""),
                            "box": (r.left, r.top, r.right, r.bottom)})
            except Exception: continue
        return out
    except Exception as e:
        print(f"[PC] elements: {type(e).__name__}"); return []

def _windows():
    """Titles of the open windows, front one first: lets him bring up the right one, and works out where things are without a picture."""
    if not WIN: return []
    try:
        import uiautomation as auto
        front = auto.GetForegroundControl().GetTopLevelControl().Name or ""
        names = [w.Name for w in auto.GetRootControl().GetChildren() if w.ControlTypeName == "WindowControl" and w.Name and w.Name != "JARVIS"]
        return ([front] if front else []) + [n for n in names if n != front][:14]
    except Exception: return []

def _focus(title, wait=6.0):
    """Bring the window whose title contains `title` to the front, waiting for it to appear (a just-launched app takes a moment)."""
    if not WIN or not title: return False
    import uiautomation as auto
    end = time.time() + wait
    while time.time() < end:
        try:
            w = auto.WindowControl(searchDepth=1, SubName=title)
            if w.Exists(0, 0):
                try: w.SetActive()
                except Exception: pass
                try: w.SetFocus()
                except Exception: pass
                time.sleep(0.25)
                front = auto.GetForegroundControl().GetTopLevelControl().Name or ""
                if title.lower() in front.lower(): return True
        except Exception: pass
        time.sleep(0.3)
    return False

_CODE_ASK = re.compile(r"\b(code|program|script|website|web ?site|web ?page|landing page|html|python|javascript|game|app)\b", re.I)

def _unfence(text): return re.sub(r"^```[\w-]*\n|\n?```\s*$", "", (text or "").strip())

ASK_CLAUDE = re.compile(r"^\W*(?:(?:hey )?jarvis,?\s*)?(?:please\s+)?(?:use|ask|get|let|have)\s+claude\s+(?:to\s+|for\s+|and\s+|on\s+)?(?:this:?\s*)?(.{6,})", re.I)

ANSWER = re.compile(r"^\W*(?:(?:hey )?jarvis,?\s*)?(?:yes|yeah|yep|yup|sure|ok(?:ay)?|go ahead|do it|go for it|please do|of course|"
                    r"no|nope|nah|don'?t|leave (?:it|them)|keep (?:it|them)|just|all of (?:it|them)|only)\b", re.I)

def _just_the_file(text):
    """The file inside a reply that may add a sentence before or after it."""
    text = text or ""
    m = re.search(r"```[\w-]*\n(.*?)\n```", text, re.S)
    if m: return m.group(1).strip()
    low = text.lower(); i = low.find("<!doctype")
    if i >= 0: return text[i:low.rfind("</html>") + 7 if "</html>" in low else len(text)].strip()
    return text.strip()

_SITE_ASK = re.compile(r"\b(website|web ?site|web ?page|landing page|home ?page|portfolio|web app|3d (site|page|experience|scene)|3d)\b", re.I)

SITE_BRIEF = """You are the lead designer and creative developer at a top studio (think Awwwards Site of the Day, Apple, Linear, Lusion,
Active Theory). Build what he asked as a premium, finished website. It must look expensive and intentional, never like a template,
a cartoon or AI slop.

ART DIRECTION FIRST. Pick one clear concept for the subject, a restrained palette (two or three neutrals plus one accent) and a
real type pairing from Google Fonts (a characterful display face plus a clean text face, e.g. Fraunces + Inter Tight, Instrument
Serif + Inter, Space Grotesk + IBM Plex Sans). Write real, specific copy for the subject: no lorem ipsum, no 'Welcome to our
website', no 'Unlock / Elevate / Seamless / Revolutionize', no emoji.

LAYOUT. Editorial and confident: large type, generous whitespace, an asymmetric grid, clear hierarchy, purposeful sections
(navigation, a hero that is an experience, content sections, footer). Fully responsive down to a 390px phone.

3D (whenever 3D is asked for or fits). three.js 0.160 via this import map:
<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js","three/addons/":"https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/"}}</script>
Make it look real, not cartoon: physically based materials (MeshPhysicalMaterial / MeshStandardMaterial with tuned roughness,
metalness, clearcoat, transmission where it fits), image-based lighting from RoomEnvironment through PMREMGenerator, ACESFilmic tone
mapping, sRGB output, soft shadows, depth and atmosphere (fog, fresnel rim light, subtle glow). Get detail from geometry and custom
shaders (noise, displacement, procedural surfaces, particles), never flat single-colour primitives. Post-processing with
EffectComposer: RenderPass, a subtle UnrealBloomPass, OutputPass. Camera moves with scroll and the mouse, smoothly damped. Cap the
pixel ratio at 2 and keep 60fps.

MOTION. GSAP + ScrollTrigger and Lenis smooth scroll, loaded as plain classic scripts before your module (they are NOT ES modules:
never import them, use the globals gsap, ScrollTrigger and Lenis):
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/ScrollTrigger.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/lenis@1.1.13/dist/lenis.min.js"></script>
Only three and three/addons are imported, inside <script type="module">. Eased, calm reveals and scroll-driven scenes; nothing
bouncy or gimmicky. One error stops the whole page, so make sure every name you use exists.

AVOID (AI slop): purple-to-blue gradient blobs, neon glow on everything, a centred hero plus three identical feature cards, emoji or
clip-art icons, rainbow colours, plain spheres and cubes in flat colours, drop-shadow overload, cramped text, default system fonts.

REAL IMAGERY, ALWAYS. A premium site lives on real photography and real 3D, never placeholders, emoji or flat shapes standing in
for things. Use your web tools to find real, free-to-use photos that fit (Unsplash, Pexels, Wikimedia Commons), pick ones with
consistent light and colour, and DOWNLOAD them into an assets folder next to index.html (cropped and sized sensibly, under about
400 KB each) instead of hot-linking. For 3D, use real assets: CC0 HDRIs and models from Poly Haven (api.polyhaven.com lists them;
dl.polyhaven.org serves the files) or the Khronos glTF sample models, downloaded into assets too; light the scene with the HDRI
(RGBELoader + PMREMGenerator) so materials reflect a real environment. Product sites show the products themselves: real photos in
rounded image cards, a hero with the product large and well lit, small floating info chips (price, stock, a check badge).

THE CRAFT DETAILS that make it feel finished: a slim announcement bar, a pill-shaped navigation with an active state, small
uppercase eyebrow labels over section titles, headings that mix a bold grotesk with an italic serif accent word in the brand colour,
badges and tags on cards ('New', '-5%'), a heart or save icon, arrow buttons, generous rounded corners, a warm off-white or deep
background (not pure white or pure black), hover states on everything clickable, and real prices, names and details for the place
he lives (Nigeria: prices in naira) unless he says otherwise. If he points to a site he likes, study it with your web tools and match
its level of craft without copying its brand.

PROCESS. Build it as index.html plus its assets folder in the current folder (CDN libraries are fine). Jarvis serves this folder at
http://127.0.0.1:8000/sites/{name}/ so models and HDRIs load. Then look at it: screenshot that address with headless Edge at 1440x900
and at 390x844, for example
& "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" --headless=new --use-angle=swiftshader --enable-unsafe-swiftshader --hide-scrollbars --virtual-time-budget=9000 --window-size=1440,900 --screenshot="$PWD\\shot-desktop.png" "http://127.0.0.1:8000/sites/{name}/"
(Edge may sit elsewhere; find it), open the PNGs and judge them hard as that lead designer: is every image real and loading, does it
look like a site people pay for? Fix whatever looks cheap, broken, empty or cartoonish, and check again, up to three rounds. Delete the
screenshots when you're done.
"""

LAST_LIMIT = [""]
def _until(msg):
    """'You've hit your 5-hour limit · resets 12:20pm (Africa/Lagos)' -> ' until 12:20pm'."""
    m = re.search(r"resets\s+(?:at\s+)?([0-9]{1,2}(?::[0-9]{2})?\s*[ap]m|[A-Z][a-z]{2}\s+\d+[^(\n]*)", msg or "", re.I)
    return f" until {m.group(1).strip()}" if m else (" for a while; I've hit my usage limit" if "limit" in (msg or "").lower() else "")

_GLOBAL_LIBS = '''<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/ScrollTrigger.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/lenis@1.1.13/dist/lenis.min.js"></script>
'''
def _fix_globals(page):
    """GSAP, ScrollTrigger and Lenis are classic scripts: an 'import Lenis from ...' kills the whole module, so load them as scripts and drop the imports."""
    fixed, n = re.subn(r"^[ \t]*import\s+[^;\n]*?from\s+['\"]https?://[^'\"]*(?:gsap|lenis|ScrollTrigger)[^'\"]*['\"];?[ \t]*\n?", "", page, flags=re.M | re.I)
    if n and "gsap.min.js\"></script>" not in fixed: fixed = fixed.replace("</head>", _GLOBAL_LIBS + "</head>", 1)
    return fixed

def _seconds_until(msg):
    """Seconds until a '... resets 12:20pm' time today (or tomorrow, if that's passed); None when there's no clock time in it."""
    m = re.search(r"resets\s+(?:at\s+)?([0-9]{1,2})(?::([0-9]{2}))?\s*([ap]m)", msg or "", re.I)
    if not m: return None
    import datetime as dt
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0); now = dt.datetime.now()
    at = now.replace(hour=h, minute=int(m.group(2) or 0), second=0, microsecond=0)
    if at <= now: at += dt.timedelta(days=1)
    return (at - now).total_seconds()

def _claude_cli():
    import shutil
    home = os.path.expanduser("~")
    for p in (shutil.which("claude"), os.path.join(home, ".local", "bin", "claude.exe"), os.path.join(home, "AppData", "Roaming", "npm", "claude.cmd")):
        if p and os.path.exists(p): return p
    return None

def _claude_write(rule, request):
    """Code written by Claude Opus through Claude Code signed in to his Claude plan (no API key, no extra bill). '' when not set up or out of usage."""
    exe = _claude_cli()
    if not exe: return ""
    import subprocess, tempfile
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}   # a key in the environment would bill the API instead of his plan
    ask = (rule + " Make it detailed, polished and beautiful: real layout, animation, interaction and finishing touches. "
           "No comments, credits or text naming Claude, Anthropic or any AI. Reply with the complete file only.\n\nRequest: " + request)
    for model in ("opus", "sonnet"):
        try:
            out = subprocess.run([exe, "-p", "--model", model, "--output-format", "text"], input=ask, capture_output=True, text=True,
                                 encoding="utf-8", timeout=420, env=env, cwd=tempfile.gettempdir(),
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            body = _just_the_file(out.stdout)
            if out.returncode == 0 and len(body) > 200:
                print(f"[WRITE] written by Claude ({model})"); return body
            print(f"[WRITE] Claude {model}: exit {out.returncode} {(out.stderr or out.stdout)[:160]!r}")
        except Exception as e: print(f"[WRITE] Claude {model}: {type(e).__name__}")
    return ""

def _dead_links(body):
    """The script, style and import-map URLs in a web page that don't load (a dead CDN link leaves the page blank)."""
    if "<html" not in body[:2000].lower() and "<!doctype" not in body[:200].lower(): return []
    urls = set(re.findall(r"""(?:src|href)\s*=\s*["'](https?://[^"']+\.(?:js|mjs|css)(?:\?[^"']*)?)["']""", body, re.I))
    urls |= set(re.findall(r"""["'](https?://[^"'\s]+\.m?js)["']""", "".join(re.findall(r"<script[^>]*importmap[^>]*>(.*?)</script>", body, re.S | re.I))))
    urls |= set(re.findall(r"""\bfrom\s+["'](https?://[^"']+)["']""", body))
    urls |= set(re.findall(r"""["'](https?://[^"'\s]+\.(?:jpe?g|png|webp|gif|glb|gltf|hdr|mp3|woff2?)(?:\?[^"']*)?)["']""", body, re.I))
    def bad(u):
        import requests
        try: return requests.get(u, timeout=8, stream=True).status_code >= 400
        except Exception: return True
    return sorted(u for u in urls if bad(u))[:20]

def _save_writing(body, request):
    """Save what Jarvis wrote under Documents/Jarvis, named after the request, with an extension that fits the content."""
    low = body.lstrip()[:400].lower()
    ext = (".html" if low.startswith(("<!doctype", "<html")) else ".py" if re.match(r"(import |from \S+ import |def |#!/usr/bin/env python)", low)
           else ".js" if re.match(r"(const |let |function |import .+ from )", low) else ".css" if re.match(r"[.#]?[\w-]+\s*\{", low) else ".txt")
    words = [w for w in re.findall(r"[a-z0-9]+", request.lower()) if w not in _FILLER][:5]
    folder = os.path.join(os.path.expanduser("~"), "Documents", "Jarvis"); os.makedirs(folder, exist_ok=True)
    base = "-".join(words) or "jarvis"; path = os.path.join(folder, base + ext); n = 2
    while os.path.exists(path): path = os.path.join(folder, f"{base}-{n}{ext}"); n += 1
    with open(path, "w", encoding="utf-8") as f: f.write(body)
    return path

_FILLER = set("i want wanted you to open the a an and then write put code there for in into on vs visual studio notepad please jarvis can could "
              "would create make build some me my of it this that".split())

def _app_exe(name):
    """The program to hand a file to: VS Code's Code.exe (its 'code' command is a batch file) or whatever is on PATH."""
    import shutil
    if name == "code":
        for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            for sub in (("Programs", "Microsoft VS Code", "Code.exe"), ("Microsoft VS Code", "Code.exe")):
                p = os.path.join(base, *sub)
                if base and os.path.exists(p): return p
    return shutil.which(name) if name else None

def _snapshot(elements):
    """Screenshot with every clickable thing boxed and numbered (the model picks a number, not a guessed spot)."""
    from PIL import ImageGrab, ImageDraw
    shot = ImageGrab.grab()
    scale = min(1.0, 1024 / shot.width)     # every pixel costs vision tokens, and the free plan allows few per minute
    img = shot.resize((int(shot.width * scale), int(shot.height * scale))) if scale < 1 else shot.copy()
    d = ImageDraw.Draw(img)
    for i, e in enumerate(elements, 1):
        l, t, r, b = [int(v * scale) for v in e["box"]]
        d.rectangle([l, t, r, b], outline=(255, 0, 180), width=2)
        d.rectangle([l, t, l + 22, t + 14], fill=(255, 0, 180)); d.text((l + 2, t + 1), str(i), fill=(255, 255, 255))
    buf = io.BytesIO(); img.convert("RGB").save(buf, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), scale, shot.size

PROMPT = """You are operating a computer to finish this task for the user: {task}
Steps so far: {log}
The screenshot shows the screen now ({w}x{h}). Clickable things are boxed in pink and numbered:
{elements}
Choose the ONE next action. Reply with JSON only, no other text:
{{"thought": "<short>", "action": "click|double_click|right_click|type|key|scroll|open|focus|wait|done|fail",
 "element": <number or null>, "x": <x on the screenshot if no element fits, else null>, "y": <y or null>,
 "text": "<text to type, or app/website to open>", "keys": "<e.g. ctrl+s, enter, alt+tab>", "amount": <scroll clicks, minus = down>,
 "risky": <true if this click or key sends, pays, buys, deletes, posts, installs or can't be undone>, "say": "<when done or failing: one short line for the user>"}}
Open windows (front first): {windows}
To bring up an open window: action focus, text = part of its title. Prefer keyboard shortcuts when they're reliable.
To type into a field, click it first. If the task is finished, action done."""

def _ask_model(describe, task, elements, data_url, size):
    els = "\n".join(f"[{i}] {e['type']} {e['name']!r}" for i, e in enumerate(elements, 1)) or "(none listed: use x and y)"
    raw = describe(data_url, PROMPT.format(task=task, log="; ".join(RUN["log"][-8:]) or "none", w=size[0], h=size[1], elements=els,
                                           windows="; ".join(_windows()) or "unknown"))
    if not raw: return None
    m = re.search(r"\{.*\}", raw, re.S)
    try: return json.loads(m.group(0)) if m else None
    except Exception: return None

def _ask_text(ns, task, elements, size):
    """No picture (the screen-reading AI is busy or at its limit): decide from the window list and the clickable things Windows reports."""
    els = "\n".join(f"[{i}] {e['type']} {e['name']!r} at {e['box']}" for i, e in enumerate(elements, 1)) or "(none listed)"
    prompt = PROMPT.replace("The screenshot shows the screen now ({w}x{h}). Clickable things are boxed in pink and numbered:",
                            "You can't see the screen this time ({w}x{h}); this is what Windows reports in the window in front:")
    try:
        r = ns["_groq_create"](model=ns["GROQ_MODEL"], max_tokens=500, temperature=0.1, messages=[{"role": "user", "content": prompt.format(
            task=task, log="; ".join(RUN["log"][-8:]) or "none", w=size[0], h=size[1], elements=els, windows="; ".join(_windows()) or "unknown")}])
        raw = r.choices[0].message.content or ""
    except Exception as e:
        print(f"[PC] text step: {type(e).__name__}"); return None
    m = re.search(r"\{.*\}", raw, re.S)
    try: return json.loads(m.group(0)) if m else None
    except Exception: return None

def _do(step, elements, scale):
    import pyautogui
    pyautogui.FAILSAFE = True; pyautogui.PAUSE = 0.15
    a = (step.get("action") or "").lower()
    x = y = None
    el = step.get("element")
    if isinstance(el, int) and 1 <= el <= len(elements):
        l, t, r, b = elements[el - 1]["box"]; x, y = (l + r) // 2, (t + b) // 2
    elif step.get("x") is not None:
        px, py = (step["x"][:2] if isinstance(step["x"], (list, tuple)) else (step["x"], step.get("y")))     # some models send x: [x, y]
        try: x, y = int(float(px) / scale), int(float(py) / scale)
        except (TypeError, ValueError): x = y = None
    if a in ("click", "double_click", "right_click"):
        if x is None: return "no target"
        {"click": pyautogui.click, "double_click": pyautogui.doubleClick, "right_click": pyautogui.rightClick}[a](x, y)
        return f"{a.replace('_', ' ')} {elements[el - 1]['name'] if isinstance(el, int) and 1 <= el <= len(elements) else (x, y)}"
    if a == "type":
        txt = str(step.get("text") or "")
        if x is not None: pyautogui.click(x, y)
        if txt.isascii() and len(txt) <= 40 and "\n" not in txt: pyautogui.write(txt, interval=0.01)
        else:                                            # accents, emoji, other scripts: through the clipboard
            import pyperclip; pyperclip.copy(txt); pyautogui.hotkey("command" if sys.platform == "darwin" else "ctrl", "v")
        return f"typed {txt[:40]!r}"
    if a == "key":
        keys = [k.strip().lower() for k in re.split(r"[+ ]", str(step.get("keys") or "")) if k.strip()]
        keys = ["command" if k in ("cmd", "win") and sys.platform == "darwin" else ("win" if k == "windows" else k) for k in keys]
        if not keys: return "no keys"
        pyautogui.hotkey(*keys); return "pressed " + "+".join(keys)
    if a == "scroll":
        if x is not None: pyautogui.moveTo(x, y)
        pyautogui.scroll(int(step.get("amount") or -5) * 120); return "scrolled"
    if a == "open":
        what = str(step.get("text") or "")
        if re.match(r"^(https?://|www\.)|\.(com|org|net|io|ng|co)\b", what):
            import webbrowser; webbrowser.open(what if what.startswith("http") else "https://" + what)
        else:
            pyautogui.press("win" if WIN else "command"); time.sleep(0.6); pyautogui.write(what, interval=0.02); time.sleep(0.8); pyautogui.press("enter")
        time.sleep(2); return f"opened {what}"
    if a == "wait": time.sleep(1.5); return "waited"
    if a == "focus":
        what = str(step.get("text") or "")
        return f"brought up {what}" if _focus(what, wait=3) else f"couldn't find a window called {what}"
    return a

# ---------------- the browser: new tabs and searches, straight in (no screen-reading needed) ----------------
SITES = {   # where "search X on <site>" goes
    "google": "https://www.google.com/search?q={q}", "youtube": "https://www.youtube.com/results?search_query={q}",
    "amazon": "https://www.amazon.com/s?k={q}", "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
    "maps": "https://www.google.com/maps/search/{q}", "google maps": "https://www.google.com/maps/search/{q}",
    "images": "https://www.google.com/search?tbm=isch&q={q}", "news": "https://news.google.com/search?q={q}",
    "github": "https://github.com/search?q={q}", "reddit": "https://www.reddit.com/search/?q={q}", "x": "https://x.com/search?q={q}",
    "twitter": "https://x.com/search?q={q}", "tiktok": "https://www.tiktok.com/search?q={q}", "instagram": "https://www.instagram.com/explore/search/keyword/?q={q}",
    "jumia": "https://www.jumia.com.ng/catalog/?q={q}", "ebay": "https://www.ebay.com/sch/i.html?_nkw={q}", "spotify": "https://open.spotify.com/search/{q}",
    "bing": "https://www.bing.com/search?q={q}", "duckduckgo": "https://duckduckgo.com/?q={q}", "chatgpt": "https://chatgpt.com/?q={q}",
}

def _browser_exe(which):
    """The browser program on this PC (his own profile, not Jarvis's window)."""
    which = (which or "").lower()
    if WIN:
        pf, pf86, local = os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LOCALAPPDATA", "")
        paths = {"chrome": [os.path.join(b, "Google", "Chrome", "Application", "chrome.exe") for b in (pf, pf86, local)],
                 "edge": [os.path.join(b, "Microsoft", "Edge", "Application", "msedge.exe") for b in (pf86, pf)],
                 "firefox": [os.path.join(b, "Mozilla Firefox", "firefox.exe") for b in (pf, pf86)],
                 "brave": [os.path.join(b, "BraveSoftware", "Brave-Browser", "Application", "brave.exe") for b in (pf, pf86, local)],
                 "opera": [os.path.join(local, "Programs", "Opera", "opera.exe")]}.get(which, [])
        return next((p for p in paths if p and os.path.isfile(p)), None)
    if sys.platform == "darwin":
        return {"chrome": "Google Chrome", "edge": "Microsoft Edge", "firefox": "Firefox", "brave": "Brave Browser", "safari": "Safari", "opera": "Opera"}.get(which)
    import shutil
    return shutil.which({"chrome": "google-chrome", "edge": "microsoft-edge", "firefox": "firefox", "brave": "brave-browser"}.get(which, which or "xdg-open"))

def open_in_browser(url, browser=""):
    import subprocess, webbrowser
    b = (browser or "").lower().replace("google chrome", "chrome").replace("microsoft edge", "edge").strip()
    exe = _browser_exe(b) if b and b != "default" else None
    try:
        if exe and sys.platform == "darwin": subprocess.Popen(["open", "-a", exe, url]); return True
        if exe:
            args = [exe, "-new-tab", url] if "firefox" in exe.lower() else [exe, url]       # Chromium browsers open a URL as a new tab
            subprocess.Popen(args, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) if WIN else 0); return True
        return webbrowser.open_new_tab(url)
    except Exception as e:
        print(f"[BROWSE] {type(e).__name__}: {e}"); return False

def build_url(query="", url="", site=""):
    from urllib.parse import quote_plus
    if url:
        u = url.strip()
        return u if re.match(r"^[a-z]+://", u) else "https://" + u.lstrip("/")
    if not query: return "about:blank"
    site = (site or "google").lower().strip()
    tpl = SITES.get(site) or SITES.get(site.replace(".com", "")) or SITES["google"]
    q = quote_plus(query) if "{q}" in tpl and "/search/{q}" not in tpl else quote_plus(query).replace("+", "%20")
    return tpl.format(q=q)

def install(ns):
    # Expose state to the separate local operator adapter; all actions still delegate to use_computer below.
    ns["_PC_CONTROL_RUN"] = RUN
    tool, app = ns["tool"], ns["app"]
    _dpi_aware()
    ui = {"state": "idle", "visible": True, "at": 0.0}

    @app.post("/ui_state")
    async def ui_state_in(payload: dict):
        ui.update(state=str(payload.get("state") or "idle"), visible=bool(payload.get("visible", True)), at=time.time()); return {"ok": True}

    @app.get("/ui_state")
    async def ui_state_out():
        st = "speaking" if RUN["busy"] and ui["state"] not in ("speaking", "listening", "session") else ui["state"]
        return {"state": st, "visible": ui["visible"], "window_open": time.time() - ui["at"] < 8, "working": RUN["busy"]}

    def say(text):
        try: ns["_broadcast_ws"]("proactive:" + text)
        except Exception: pass
        try: ns["conversation"].append({"role": "assistant", "content": text})    # so "yes" or "what happened?" make sense next turn
        except Exception: pass
        print(f"[PC] said: {text}")

    def minimise_jarvis():
        """Get the Jarvis window out of the way so the clicks land on the real screen (the floating head stays)."""
        if not WIN: return
        try:
            import ctypes; u = ctypes.windll.user32
            hwnd = u.FindWindowW(None, "JARVIS")
            if hwnd: u.ShowWindow(hwnd, 6)            # SW_MINIMIZE
        except Exception: pass

    def run():
        RUN.update(busy=True, stop=False, steps=0)
        t0 = time.time(); describe = ns["_describe_image"]
        try:
            minimise_jarvis(); time.sleep(0.8)
            while not RUN["stop"] and RUN["steps"] < MAX_STEPS and time.time() - t0 < MAX_SECONDS:
                els = _elements()
                url, scale, size = _snapshot(els)
                step = _ask_model(describe, RUN["task"], els, url, size)
                if step is None: step = _ask_text(ns, RUN["task"], els, size)      # no picture this time: go by what Windows reports
                if step is None: say("I couldn't read the screen just now, so I've stopped."); return
                a = (step.get("action") or "").lower()
                if a == "done": say(step.get("say") or "Done."); return
                if a == "fail": say(step.get("say") or "I couldn't finish that one."); return
                target = ""
                el = step.get("element")
                if isinstance(el, int) and 1 <= el <= len(els): target = els[el - 1]["name"]
                risky = bool(step.get("risky")) or bool(RISKY.search(f"{target} {step.get('keys') or ''}" if a in ("click", "double_click", "key") else ""))
                if risky and not RUN["ok_risky"] and (ns.get("CONFIG") or {}).get("agent_ask_first", True) is not False:
                    RUN["pending"] = step
                    say(f"Before I {a.replace('_', ' ')} {target or step.get('keys') or 'that'}: it can't be undone. Shall I go ahead?")
                    return
                RUN["ok_risky"] = False                       # a yes covers one step, not the rest of the job
                RUN["log"].append(_do(step, els, scale)); RUN["steps"] += 1
                time.sleep(0.7)                               # let the app react before looking again
            if RUN["stop"]: say("Stopped.")
            else: say("That's taking longer than it should, so I've stopped where I am.")
        except Exception as e:
            if "FailSafe" in type(e).__name__: say("You threw the mouse in the corner, so I stopped.")
            else: print(f"[PC] {type(e).__name__}: {e}"); say("Something went wrong on the screen, so I stopped.")
        finally: RUN["busy"] = False

    @tool("use_computer",
          "Do something on his PC by looking at the screen and clicking and typing like a person, only when it truly needs an app's own "
          "window ('fill in this form', 'turn on dark mode in Settings', 'export the project in Premiere'). Slow: for files, folders, disk "
          "space, installs, fixing or checking the PC, research or writing, use deep_work instead. "
          "Runs in the background and reports back. action: start (with task), stop, continue (after he said yes to a step that "
          "can't be undone: confirmed=true).",
          {"task": {"type": "string"}, "action": {"type": "string"}, "confirmed": {"type": "boolean"}}, [])
    def use_computer(task="", action="start", confirmed=False):
        a = (action or "start").lower()
        if a == "stop":
            RUN["stop"] = True; RUN["pending"] = None
            return "Stopping." if RUN["busy"] else "Nothing's running."
        try: import pyautogui  # noqa: F401
        except Exception: return "Screen control needs one more part: pip install pyautogui, then restart me."
        if a == "continue":
            if not RUN["pending"] and not RUN["task"]: return "There's nothing waiting to carry on."
            if not confirmed: return "Ask him whether to go ahead with that step; only continue with confirmed=true after a yes."
            RUN["ok_risky"] = True; RUN["pending"] = None
        else:
            if not task: return "What should I do on the screen?"
            if RUN["busy"]: return "I'm still on the last job. Say stop first if you want this one instead."
            RUN.update(task=task, log=[], pending=None, ok_risky=bool(confirmed))
        RUN["busy"] = True                       # now, not in the thread: a second call a moment later must not start a twin run
        threading.Thread(target=run, daemon=True).start()
        return "On it. I'm driving the screen now: say stop if you need it back."

    @tool("type_text",
          "Type text and/or press keys in the window that's in front, without looking at the screen: fast and reliable. "
          "For 'open Notepad and type X': open_app first, then this. keys: a shortcut pressed after the text, e.g. enter, ctrl+s.",
          {"text": {"type": "string"}, "keys": {"type": "string"}, "window": {"type": "string", "description": "part of the window's title, e.g. Notepad: it's brought to the front first"}}, [])
    def type_text(text="", keys="", window=""):
        if RUN["busy"]: return "I'm working the screen right now. Say stop first."
        try:
            if window and not _focus(window): return f"I couldn't bring up {window} to type into it."
            if not window: time.sleep(0.6)                             # let a window that was just opened take the keyboard
            done = [_do({"action": "type", "text": text}, [], 1)] if text else []
            if keys: done.append(_do({"action": "key", "keys": keys}, [], 1))
            return ("Done: " + ", then ".join(done) + ".") if done else "Nothing to type."
        except Exception as e: return f"Couldn't type there: {type(e).__name__}."

    @tool("write_into_app",
          "Write something and put it straight into an app: 'open VS Code and write the code for a 3D website', 'write a letter in Notepad', "
          "'put a shopping list in Word'. It writes the content itself (code, letter, list...), saves it in Documents/Jarvis and opens that file in the app.",
          {"app": {"type": "string", "description": "notepad, vs code, word..."}, "request": {"type": "string", "description": "what to write, in his words"}},
          ["app", "request"])
    def site_job(request, app, retried=False):
        """A website built like a studio would: designed, built, screenshotted and refined on his PC, then opened in his editor and browser."""
        import subprocess
        exe = _claude_cli(); home = os.path.expanduser("~")
        words = [w for w in re.findall(r"[a-z0-9]+", request.lower()) if w not in _FILLER][:5]
        base = os.path.join(home, "Documents", "Jarvis", "sites", "-".join(words) or "site"); folder, n = base, 2
        while os.path.exists(folder): folder = f"{base}-{n}"; n += 1
        os.makedirs(folder)
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        name = os.path.basename(folder)
        ask = (SITE_BRIEF.replace("{name}", name) + "\nWhat he asked for: " + request + "\n\nWhen it's finished, reply with only what Jarvis says to him: one or two "
               "short spoken sentences on what you built, plain words, first person. Never mention Claude, Anthropic or any AI.")
        said = ""
        for model in ("opus", "sonnet"):
            try:
                out = subprocess.run([exe, "-p", "--model", model, "--effort", "high", "--permission-mode", "auto", "--output-format", "text"],
                                     input=ask, capture_output=True, text=True, encoding="utf-8", timeout=2400, env=env, cwd=folder,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                said = (out.stdout or "").strip()
                if out.returncode == 0 and os.path.exists(os.path.join(folder, "index.html")): print(f"[SITE] {model} built {folder}"); break
                print(f"[SITE] {model}: exit {out.returncode} {(out.stderr or out.stdout or '')[:200]!r}"); said = ""
                if "limit" in (out.stderr or out.stdout or "").lower(): LAST_LIMIT[0] = out.stderr or out.stdout; break   # both models share the plan's limit
            except Exception as e: print(f"[SITE] {model}: {type(e).__name__}: {e}")
        page = os.path.join(folder, "index.html")
        if not os.path.exists(page):
            wait = _seconds_until(LAST_LIMIT[0]) if LAST_LIMIT[0] else None
            if wait is not None and not retried:     # his plan's limit: build it, properly, the moment it lifts (a weaker model only makes slop)
                ns["_broadcast_ws"](f"proactive:My design tools are resting{_until(LAST_LIMIT[0])}, sir. I'll build it then and open it for you.")
                LAST_LIMIT[0] = ""; time.sleep(wait + 120); return site_job(request, app, retried=True)
            ns["_broadcast_ws"]("proactive:I couldn't build that site just now, sir" + (_until(LAST_LIMIT[0]) or "") + "."); return
        try:
            with open(page, encoding="utf-8") as f: html = f.read()
            if _fix_globals(html) != html:
                with open(page, "w", encoding="utf-8") as f: f.write(_fix_globals(html))
        except Exception: pass
        code = _app_exe("code")
        if code: subprocess.Popen([code, folder, page])           # the project in his editor...
        if WIN: os.startfile(f"http://127.0.0.1:8000/sites/{os.path.basename(folder)}/")   # ...and the site in his browser, served so 3D assets load
        said = re.sub(r"\b(?:Claude(?: Code)?|Anthropic)\b", "I", said)
        ns["_broadcast_ws"]("proactive:" + (said or "Your site's ready, sir.") + " It's open in VS Code and your browser.")

    def write_into_app(app="", request=""):
        if RUN["busy"]: return "I'm working the screen right now. Say stop first."
        if _SITE_ASK.search(request) and _CODE_ASK.search(request) and _claude_cli():     # a website: designed properly, not dashed off
            threading.Thread(target=site_job, args=(request, app), daemon=True).start()
            return "I'm designing it properly, so give me a few minutes. I'll open it in VS Code and your browser when it's done."
        rule = (f"Write exactly what is asked; it goes straight into {app}. Output only the content itself: "
                 "no explanation, no markdown fences. A poem, letter, story, list or notes is plain text, never HTML or code. Only when he "
                 "asks for code, a program, a website or a web page, write complete runnable code (a website: one self-contained HTML file). "
                 "For 3D use three.js exactly like this, nothing older: <script type=\"importmap\">{\"imports\":{\"three\":"
                 "\"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js\",\"three/addons/\":"
                 "\"https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/\"}}</script> then <script type=\"module\"> import * as THREE "
                 "from 'three'; import { OrbitControls } from 'three/addons/controls/OrbitControls.js'; "
                 "Use no outside images, textures, 3D models or fonts (made-up URLs don't load): colours, emissive or standard materials, "
                 "lights and shapes built in code only, bright enough to see on a dark background.")
        body = _claude_write(rule, request) if _CODE_ASK.search(request) else ""   # code: Claude Opus on his own Claude plan, when installed
        if not body:
            try:
                r = ns["_groq_create"](model=ns["GROQ_MODEL"], max_tokens=4000, temperature=0.3, messages=[
                    {"role": "system", "content": rule}, {"role": "user", "content": request}])
                body = _unfence(r.choices[0].message.content)
            except Exception as e: print(f"[WRITE] {type(e).__name__}: {str(e)[:160]}"); return f"I couldn't write that just now ({type(e).__name__})."
        if not body: return "I couldn't write that just now."
        dead = _dead_links(body)
        if dead:                                       # a web page whose libraries don't load shows nothing: have it fixed once
            print(f"[WRITE] dead links, fixing: {dead}")
            try:
                r = ns["_groq_create"](model=ns["GROQ_MODEL"], max_tokens=4000, temperature=0.2, messages=[
                    {"role": "system", "content": "Fix this file so every link loads. Output only the whole fixed file, no fences, no explanation."},
                    {"role": "user", "content": f"These links are dead (404 or unreachable): {', '.join(dead)}. Replace dead library links with working CDN "
                     f"links (for three.js use the 0.160.0 import map on cdn.jsdelivr.net); drop dead images and textures and use colours "
                     f"and materials instead. Adjust the code to match.\n\n{body}"}])
                fixed = _unfence(r.choices[0].message.content)
                if fixed and len(_dead_links(fixed)) < len(dead): body = fixed
            except Exception as e: print(f"[WRITE] fix failed: {type(e).__name__}")
        named = ns["_app_named"](app) or app.lower(); title = ns["_app_title"](named)
        path = _save_writing(body, request)
        print(f"[WRITE] {len(body.splitlines())} lines saved to {path}; opening it in {title}")
        exe = _app_exe(ns["_APP_ALIASES"].get(named, named))
        if exe:                                         # open the saved file itself: nothing depends on keystrokes landing in a half-started app
            import subprocess; subprocess.Popen([exe, path])
            if _focus(os.path.basename(path), wait=20): return f"Written into {title}: {len(body.splitlines())} lines, saved as {os.path.basename(path)} in Documents, Jarvis."
            print(f"[WRITE] {title} didn't show {os.path.basename(path)} in time")
        os.startfile(path) if WIN else None             # an app we can't start with a file: open it with whatever handles that kind of file
        return f"I saved it as {os.path.basename(path)} in Documents, Jarvis, and opened it."

    CLAUDE = {"proc": None, "task": "", "stop": False, "asked": ""}

    def claude_job(task, follow_up=False):
        """Claude Code, signed in to his Claude plan, does the whole job on the PC with its own tools; Jarvis says the result."""
        import subprocess
        exe = _claude_cli(); home = os.path.expanduser("~")
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}        # his plan, never a pay-per-use key
        folder = os.path.join(home, "Documents", "Jarvis"); os.makedirs(folder, exist_ok=True)
        ask = ("You are Jarvis, Gaius's assistant, working on his Windows PC; your final reply is read aloud in Jarvis's voice. "
               f"His home folder is {home}. Do the task completely yourself with your tools, then check it worked. Save any document, report or "
               f"other file you make in {folder} unless he named a place. Don't delete or overwrite his files unless he clearly asked for that; "
               "when he has asked you to delete or clear things, do it without asking again, sending them to the Recycle Bin (never "
               "permanent deletion), and say how many went. Ask him a question only if the task is truly unclear or would be irreversible. "
               "When you're done, reply with only what Jarvis says to him: one to three short spoken sentences in plain words, first person, "
               "no markdown, naming any file you made. Never mention Claude, Anthropic or any AI behind you. If you couldn't do it, say why "
               "in one sentence.\n\nTask: " + task)
        if follow_up: ask = f"He answered your last question: \"{task}\". Carry on with the job now, same rules as before for your reply."
        said = ""
        for model in ("opus", "sonnet"):
            if CLAUDE["stop"]: break
            try:
                p = subprocess.Popen([exe, "-p", *(["--continue"] if follow_up else []), "--model", model, "--permission-mode", "auto", "--output-format", "text"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                     cwd=home, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                CLAUDE["proc"] = p
                out, err = p.communicate(ask, timeout=1800)
                said = (out or "").strip()
                if p.returncode == 0 and said: print(f"[CLAUDE] {model} done: {said[:200]!r}"); break
                print(f"[CLAUDE] {model}: exit {p.returncode} {(err or out or '')[:200]!r}"); said = ""
                if "limit" in (err or out or "").lower(): LAST_LIMIT[0] = err or out; break
            except subprocess.TimeoutExpired:
                p.kill(); said = "That job ran past half an hour, so I stopped it."; break
            except Exception as e: print(f"[CLAUDE] {model}: {type(e).__name__}: {e}")
        stopped = CLAUDE["stop"]; CLAUDE.update(proc=None, task="", stop=False)
        if stopped: return                                       # cancelled: say nothing
        said = re.sub(r"\b(?:Claude(?: Code)?|Anthropic)\b", "I", said)              # it's all Jarvis to him
        CLAUDE["asked"] = said if said.rstrip().endswith("?") else ""          # a question back: his next yes / no carries the job on
        ns["_broadcast_ws"]("proactive:" + (said or "I couldn't finish that one, sir" + (_until(LAST_LIMIT[0]) or ". Try again a bit later") + "."))

    @tool("deep_work",
          "Do a big job properly with your deeper toolkit, which works on this PC with its own tools (it runs commands, reads and changes files and "
          "folders, installs and fixes things, researches, writes long documents and reports, plans). Use it for anything heavy: 'organise my "
          "Downloads folder', 'find out why my PC is slow and fix it', 'research X and write me a report', 'plan my week', 'set up a Python "
          "project for...'. Not for quick questions, chat, timers, music or opening one app. It runs in the background and reports back "
          "when done; tell him you're on it. To him this is just you working: never call it a separate tool or AI.",
          {"task": {"type": "string", "description": "the whole job, in his words, with every detail he gave"}}, ["task"])
    def deep_work(task=""):
        if not _claude_cli(): return "I can't take on jobs that big on this PC yet; my deeper toolkit isn't installed."
        if CLAUDE["proc"] or CLAUDE["task"]: return f"I'm still on the last big job: {CLAUDE['task'][:80]}. Say cancel all to stop it."
        CLAUDE["task"] = task; CLAUDE["stop"] = False; CLAUDE["asked"] = ""
        threading.Thread(target=claude_job, args=(task,), daemon=True).start()
        return "On it. I'll tell you when it's done."
    ns["_deep_work"] = deep_work
    ns["_deep_work_ready"] = lambda: bool(_claude_cli())

    def stop_claude():
        p = CLAUDE.get("proc")
        if not (p or CLAUDE["task"]): return False
        CLAUDE["stop"] = True
        if p:
            try: p.kill()
            except Exception: pass
        CLAUDE.update(proc=None, task=""); return True
    ns["_stop_claude"] = stop_claude

    def claude_hook(text):                                       # "use Claude to ...", "ask Claude ...": straight to Claude, no guessing
        if CLAUDE["asked"] and not (CLAUDE["proc"] or CLAUDE["task"]) and ANSWER.match(text or ""):   # his answer to its question
            CLAUDE["asked"] = ""; CLAUDE["task"] = text
            threading.Thread(target=claude_job, args=(text, True), daemon=True).start()
            return "Right, carrying on."
        m = ASK_CLAUDE.match(text or "")
        return deep_work(m.group(1).strip()) if m else None
    ns.setdefault("_CHAT_HOOKS", []).insert(0, claude_hook)     # before the quick replies, so "use Claude to write..." isn't taken as a write

    @tool("browse",
          "Open a new browser tab and go somewhere or search: 'open a new tab in Chrome and search X', 'search X on YouTube / Amazon / "
          "Google', 'open youtube.com', 'open a new tab'. Use this (not open_app or search_web) whenever he wants it in the browser. "
          "query: what to search; url: a site to open instead; site: google (default), youtube, amazon, wikipedia, maps, images, news, "
          "github, reddit, x, tiktok, jumia, ebay, spotify...; browser: chrome, edge, firefox, brave or default.",
          {"query": {"type": "string"}, "url": {"type": "string"}, "site": {"type": "string"}, "browser": {"type": "string"}}, [])
    def browse(query="", url="", site="", browser=""):
        link = build_url(query, url, site)
        if link == "about:blank": link = "chrome://newtab" if "chrome" in (browser or "").lower() or "edge" in (browser or "").lower() else "about:blank"
        if not open_in_browser(link, browser):
            return f"I couldn't open {browser or 'the browser'}." + (" Is it installed?" if browser else "")
        where = f" in {browser.title()}" if browser and browser.lower() != "default" else ""
        if query: return f"Searching {site.title() if site else 'Google'} for {query}{where}."
        return f"Opened {url}{where}." if url else f"New tab open{where}."

    @tool("start_with_computer", "Turn on or off Jarvis starting by himself when the computer starts ('start with Windows', "
          "'don't start when I log in').", {"on": {"type": "boolean"}}, ["on"])
    def start_with_computer(on=True):
        hooks = ns.get("APP_HOOKS") or {}
        if "set_startup" not in hooks: return "That only works in the installed Jarvis app."
        hooks["set_startup"](bool(on))
        return "I'll start with the computer from now on." if on else "I won't start by myself any more."

    words = (r"\b(on my (computer|pc|laptop|screen)|use (my|the) (computer|pc|mouse|keyboard)|click|double.?click|type (in|into|it)|fill (in|out)|"
             r"in (chrome|edge|firefox|explorer|file explorer|settings|excel|word|powerpoint|photoshop|premiere|vs ?code|notepad|outlook|steam)|"
             r"take over|drive|do it for me|stop (that|it|clicking|driving)|carry on|continue|start (with|when) (windows|my (computer|pc|laptop))|"
             r"(on|at) (startup|start ?up|log ?in))\b")
    ns["_TOOL_GROUPS"].append((words, ("use_computer", "start_with_computer", "type_text")))
    ns["_TOOL_GROUPS"].append((r"\b(type|write|press|hit enter|code|put it)\b", ("type_text", "open_app", "write_into_app")))
    bwords = (r"\b(chrome|edge|firefox|brave|opera|safari|browser|new tab|tabs?|google (it|that|for)|search (for|on|up)|on (youtube|amazon|google|jumia|ebay|"
              r"reddit|github|tiktok|wikipedia)|youtube|website|\w+\.(com|org|net|ng|io|co|ai|dev|app|tv))\b")
    ns["_TOOL_GROUPS"].append((bwords, ("browse",)))
    ns["_TOOL_GROUPS"].append((r"\b(claude|organi[sz]e|tidy|clean ?up|sort|rename|move|folders?|files?|install|uninstall|fix|repair|diagnos\w*|"
                               r"why is my|slow|set ?up|configure|research|report|document|essay|plan|analy[sz]e|compare|investigate|automate|script)\b",
                               ("deep_work",)))
    words = words + "|" + bwords
    ns["_TOOL_GROUPS"].append((r"^\s*(yes|yeah|yep|sure|go ahead|do it|please do|ok(ay)?|no|nope|stop|cancel|don'?t)\b", ("use_computer",)))
    _needs = ns["_needs_tool"]
    ns["_needs_tool"] = lambda text: bool(re.search(words, (text or "").lower())) or _needs(text)
    print("[PC] screen control ready")
