"""Jarvis's floating head: a small see-through window with his dot face that stays on top of everything while the Jarvis window is
minimised or closed. It bobs gently, glows a paler gold while he listens and talks when he talks (Jarvis gold, like the face in the window). Click it to bring Jarvis back; drag it
anywhere (it remembers where); right-click for the menu. jarvis_app.py starts it as its own process: Jarvis.exe --head

Watch mode (on by default, right-click to switch): a wristwatch sits on the screen showing the time. When he's called ("Hey Jarvis") his
head rises out of the watch face as a blue hologram on a beam of light, like a call on Captain Man's watch, and sinks back when he's done.
"""
import json, math, os, random, sys, threading, time, urllib.request

SERVER = os.environ.get("JARVIS_SERVER", "http://127.0.0.1:8000")
HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 180, 220
SHEETS = {"idle": 120, "listen": 72, "speak": 48}
FPS = 12
KEY = "#010203"          # Windows: this exact colour is see-through

# watch mode layout: the head (W x H) rises out of the middle of the watch face
WW, WH = 220, 440
CX, FACE_CY, FACE_R = WW // 2, 318, 58
HEAD_X = (WW - W) // 2
RISE_S, LINGER_S = 0.55, 2.0         # how long the rise takes, and how long he stays up after he's done
HOLO = (110, 215, 255)               # hologram blue

def models_dir():
    for d in (os.path.join(os.getcwd(), "models", "head"), os.path.join(HERE, "models", "head"),
              os.path.join(getattr(sys, "_MEIPASS", HERE), "models", "head")):
        if os.path.isdir(d): return d
    return os.path.join(HERE, "models", "head")

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # Jarvis is on this PC: never through a proxy

def http(path, data=None, timeout=1.5):
    req = urllib.request.Request(SERVER + path, data=None if data is None else json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if data is None else "POST")
    with _DIRECT.open(req, timeout=timeout) as r: return json.loads(r.read() or b"{}")

def load_prefs():
    try:
        with open("head.json", encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def save_prefs(**kw):
    p = load_prefs(); p.update(kw)
    try:
        with open("head.json", "w", encoding="utf-8") as f: json.dump(p, f)
    except Exception: pass

def load_pos(sw, sh, w, h):
    p = load_prefs()
    try:
        if 0 <= p["x"] <= sw - 60 and 0 <= p["y"] <= sh - 60: return min(p["x"], sw - w), min(p["y"], sh - h)
    except Exception: pass
    return sw - w - 40, sh - h - 90          # bottom right, above the taskbar

def holo(img):
    """His gold dot face as a blue hologram: tinted by brightness, with see-through scan lines."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img.convert("RGBA")).astype(np.float32)
    lum = a[..., :3].max(axis=2, keepdims=True) / 255.0
    out = np.empty_like(a)
    out[..., :3] = np.clip(np.array(HOLO, np.float32) * (0.45 + 0.9 * lum) + 70 * lum ** 3, 0, 255)
    out[..., 3] = a[..., 3] * 0.92
    out[::4, :, 3] = 0                                   # every 4th row see-through: the scan lines of a projection
    return Image.fromarray(out.astype(np.uint8), "RGBA")

def ease(p): return p * p * (3 - 2 * p)

def main():
    import tkinter as tk
    root = tk.Tk(); root.title("Jarvis head"); root.overrideredirect(True)
    root.attributes("-topmost", True)
    if sys.platform == "win32":
        root.configure(bg=KEY); root.attributes("-transparentcolor", KEY); bg = KEY
    elif sys.platform == "darwin":
        root.attributes("-transparent", True); root.configure(bg="systemTransparent"); bg = "systemTransparent"
    else: bg = "black"
    canvas = tk.Canvas(root, width=W, height=H, bg=bg, highlightthickness=0, bd=0); canvas.pack()

    def flat(im):        # Windows is see-through by colour key: blend the soft edges onto that colour
        if sys.platform != "win32": return im
        from PIL import Image
        back = Image.new("RGBA", im.size, KEY); back.alpha_composite(im); return back

    frames, holo_pil, holo_tk = {}, {}, {}
    try: from PIL import Image, ImageTk          # quick (Tk's own PNG reader takes seconds on these strips)
    except ImportError: Image = None
    for name, n in SHEETS.items():
        path = os.path.join(models_dir(), name + ".png"); out = []
        if Image is not None:
            sheet = Image.open(path).convert("RGBA")
            crops = [sheet.crop((i * W, 0, i * W + W, H)) for i in range(n)]
            out = [ImageTk.PhotoImage(flat(c), master=root) for c in crops]
            try:
                holo_pil[name] = [flat(holo(c)) for c in crops]
                holo_tk[name] = [ImageTk.PhotoImage(c, master=root) for c in holo_pil[name]]
            except Exception as e: print(f"[HEAD] no hologram look ({type(e).__name__}: {e})")
        else:
            sheet = tk.PhotoImage(file=path)
            for i in range(n):
                f = tk.PhotoImage(width=W, height=H)
                f.tk.call(f, "copy", sheet, "-from", i * W, 0, i * W + W, H, "-to", 0, 0)
                out.append(f)
        frames[name] = out
    can_watch = all(holo_tk.get(k) for k in SHEETS)

    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    S = {"x": 0, "y": 0, "show": False, "state": "idle", "drag": None, "moved": False, "ui": {}, "seen": 0.0, "startup": None,
         "watch": can_watch and load_prefs().get("watch", True), "rise": 0.0, "active": 0.0, "crop": None, "last": time.time()}

    # ---- the two looks: the plain floating head, and the watch the head rises out of ----
    item = None; watch = {}
    def build():
        nonlocal item
        canvas.delete("all"); watch.clear()
        w, h = (WW, WH) if S["watch"] else (W, H)
        canvas.configure(width=w, height=h)
        S["x"], S["y"] = load_pos(sw, sh, w, h)
        root.geometry(f"{w}x{h}+{S['x']}+{S['y']}")
        if not S["watch"]:
            item = canvas.create_image(0, 0, anchor="nw", image=frames["idle"][0]); return
        top, bot = FACE_CY - FACE_R, FACE_CY + FACE_R
        strap = "#1b1f27"
        canvas.create_polygon(CX - 34, top - 34, CX + 34, top - 34, CX + 40, top + 10, CX - 40, top + 10, fill=strap, outline="#2a303b", smooth=False)
        canvas.create_polygon(CX - 40, bot - 10, CX + 40, bot - 10, CX + 34, WH - 2, CX - 34, WH - 2, fill=strap, outline="#2a303b")
        for yy in range(int(bot) + 14, WH - 6, 9):                       # strap holes
            canvas.create_oval(CX - 2, yy, CX + 2, yy + 4, fill="#0c0e12", outline="")
        canvas.create_rectangle(CX + FACE_R + 2, FACE_CY - 9, CX + FACE_R + 9, FACE_CY + 9, fill="#b8862b", outline="#7a5a1c")   # crown
        canvas.create_oval(CX - FACE_R - 7, FACE_CY - FACE_R - 7, CX + FACE_R + 7, FACE_CY + FACE_R + 7, fill="#2a2f3a", outline="#c39136", width=3)
        canvas.create_oval(CX - FACE_R, FACE_CY - FACE_R, CX + FACE_R, FACE_CY + FACE_R, fill="#05070b", outline="#11151c", width=2)
        watch["ring"] = canvas.create_oval(CX - FACE_R + 5, FACE_CY - FACE_R + 5, CX + FACE_R - 5, FACE_CY + FACE_R - 5, outline="#1c2a3a", width=2)
        watch["lens"] = canvas.create_oval(CX - 13, FACE_CY - 30, CX + 13, FACE_CY - 18, fill="#0d1a24", outline="#244a63", width=1)
        watch["time"] = canvas.create_text(CX, FACE_CY + 6, text="", fill="#f1e6cf", font=("Segoe UI" if sys.platform == "win32" else "Helvetica", 20, "bold"))
        watch["label"] = canvas.create_text(CX, FACE_CY + 30, text="JARVIS", fill="#c39136", font=("Segoe UI" if sys.platform == "win32" else "Helvetica", 8, "bold"))
        # the beam and the head go over the watch: he comes up out of the lens
        stip = {} if sys.platform == "darwin" else {"stipple": "gray25"}       # Mac's Tk can't stipple: a plain beam there
        watch["beam"] = canvas.create_polygon(0, 0, 0, 0, 0, 0, 0, 0, fill="#7fdcff", outline="", state="hidden", **stip)
        item = canvas.create_image(HEAD_X, FACE_CY, anchor="nw", state="hidden")
    build()
    root.withdraw()

    def poll():          # his state and whether the big window is showing, from the page's own reports to the server
        while True:
            try:
                S["ui"] = http("/ui_state"); S["seen"] = time.time()
            except Exception: pass
            time.sleep(0.25)
    threading.Thread(target=poll, daemon=True).start()

    def want_shown():
        ui = S["ui"]
        if time.time() - S["seen"] > 6: return False                 # the server is gone: Jarvis is shutting down
        return not ui.get("window_open") or not ui.get("visible")

    t0 = time.time()
    def draw_watch(sheet, k, now):
        dt = min(0.3, now - S["last"])
        if sheet != "idle": S["active"] = now
        up = now - S["active"] < LINGER_S
        S["rise"] = min(1.0, S["rise"] + dt / RISE_S) if up else max(0.0, S["rise"] - dt / RISE_S)
        p = ease(S["rise"])
        canvas.itemconfigure(watch["time"], text=time.strftime("%H:%M"))
        lit = p > 0.02
        canvas.itemconfigure(watch["ring"], outline="#6fd6ff" if lit else "#1c2a3a")
        canvas.itemconfigure(watch["lens"], fill="#bff0ff" if lit else "#0d1a24", outline="#6fd6ff" if lit else "#244a63")
        if not lit:
            canvas.itemconfigure(item, state="hidden"); canvas.itemconfigure(watch["beam"], state="hidden"); return
        float_y = 3 * math.sin((now - t0) * 1.6) if p >= 1 else 0
        top = FACE_CY - p * FACE_CY + float_y                       # from the middle of the face up to the top of the window
        vis = int(min(H, FACE_CY - 24 - top))                       # he comes out of the lens, so nothing below it shows
        flicker = p >= 1 and random.random() < 0.03                 # a projection that isn't quite steady
        if vis <= 2 or flicker: canvas.itemconfigure(item, state="hidden")
        else:
            if vis >= H: img = holo_tk[sheet][k]
            else:
                img = ImageTk.PhotoImage(holo_pil[sheet][k].crop((0, 0, W, vis)), master=root); S["crop"] = img   # keep it alive
            canvas.itemconfigure(item, image=img, state="normal"); canvas.coords(item, HEAD_X, top)
        lens_y, head_bot = FACE_CY - 24, top + min(H, vis) - 20
        spread = 16 + 64 * p
        canvas.coords(watch["beam"], CX - 12, lens_y, CX + 12, lens_y, CX + spread, head_bot, CX - spread, head_bot)
        canvas.itemconfigure(watch["beam"], state="normal" if head_bot < lens_y - 4 else "hidden")

    def tick():
        show = want_shown()
        if show != S["show"]:
            S["show"] = show
            if show: root.deiconify(); root.attributes("-topmost", True)
            else: root.withdraw()
        now = time.time()
        if show:
            st = (S["ui"].get("state") or "idle")
            sheet = "speak" if st == "speaking" else "listen" if st in ("listening", "session") else "idle"
            n = len(frames[sheet]); k = int((now - t0) * FPS) % n
            if S["watch"]: draw_watch(sheet, k, now)
            else:
                canvas.itemconfigure(item, image=frames[sheet][k])
                if S["drag"] is None:                                    # a slow float up and down
                    bob = int(round(3 * math.sin((now - t0) * 1.3)))
                    root.geometry(f"+{S['x']}+{S['y'] + bob}")
        S["last"] = now
        root.after(int(1000 / FPS), tick)

    def press(e): S["drag"] = (e.x_root, e.y_root, S["x"], S["y"]); S["moved"] = False
    def motion(e):
        if not S["drag"]: return
        dx, dy = e.x_root - S["drag"][0], e.y_root - S["drag"][1]
        if abs(dx) + abs(dy) > 4: S["moved"] = True
        S["x"], S["y"] = S["drag"][2] + dx, S["drag"][3] + dy
        root.geometry(f"+{S['x']}+{S['y']}")
    def release(e):
        moved = S["moved"]; S["drag"] = None
        if moved: save_prefs(x=S["x"], y=S["y"])
        else: open_jarvis()
    def open_jarvis():
        try: http("/app/open_window", {})
        except Exception: pass

    menu = tk.Menu(root, tearoff=0)
    start_var = tk.BooleanVar(value=False)
    watch_var = tk.BooleanVar(value=S["watch"])
    def toggle_startup():
        try: http("/app/startup", {"on": bool(start_var.get())})
        except Exception: pass
    def toggle_watch():
        S["watch"] = bool(watch_var.get()) and can_watch; S["rise"] = 0.0
        save_prefs(watch=S["watch"]); build()
    def quit_jarvis():
        try: http("/app/quit", {}, timeout=3)
        except Exception: pass
        root.destroy()
    menu.add_command(label="Open Jarvis", command=open_jarvis)
    if can_watch: menu.add_checkbutton(label="Watch mode", variable=watch_var, command=toggle_watch)
    menu.add_checkbutton(label="Start with my computer", variable=start_var, command=toggle_startup)
    menu.add_separator()
    menu.add_command(label="Quit Jarvis", command=quit_jarvis)
    def popup(e):
        try: start_var.set(bool(http("/app/startup").get("on")))
        except Exception: pass
        menu.tk_popup(e.x_root, e.y_root)

    canvas.bind("<ButtonPress-1>", press); canvas.bind("<B1-Motion>", motion); canvas.bind("<ButtonRelease-1>", release)
    canvas.bind("<Button-3>", popup); canvas.bind("<Button-2>", popup)          # Mac's right click is Button-2
    tick(); root.mainloop()

if __name__ == "__main__":
    main()
