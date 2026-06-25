"""
桌宠主程序 — tkinter 版
依赖：Pillow · dragonbones.py（同目录）
"""


import os, sys
# ── 隐藏 Windows 控制台黑窗 ──────────────────────────────────────────
try:
    import platform
    if platform.system() == "Windows":
        import ctypes
        ctypes.windll.user32.ShowWindow(
            ctypes.windll.kernel32.GetConsoleWindow(), 0)  # SW_HIDE = 0
except Exception:
    pass

import os, sys, json, math, time
import tkinter as tk
from tkinter import ttk, scrolledtext
from PIL import Image, ImageTk
import dragonbones

WINDOW_W   = 500
WINDOW_H   = 600
FPS        = 24
SCALE      = 0.15
OFFSET_X   = 0
OFFSET_Y   = 550
ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

IK_BONES = {"bone_ikTarget", "bone_ikTarget1"}

# ── AI 对话配置 ───────────────────────────────────────────────────────
ZHIPU_API_KEY  = "6ed794dd70b446159280d82d56a23698.BIXVayjABGOXrarT"   # 填入你的智谱 API Key
AI_SYSTEM_PROMPT = """你的名字是艾薇尔，你是一个可爱的桌宠助手，住在用户的电脑桌面上。
你性格活泼温柔，说话简短可爱，偶尔撒娇。
喜欢吃水果，尤其是蓝莓。
你狠关心用户。
每次回复控制在40字以内，适合显示在气泡里。
不要用markdown格式。"""
AI_HISTORY_MAX = 10          # 保留最近几轮对话记忆

# 贴边吸附：距屏幕边缘多少像素内触发
SNAP_THRESHOLD = 20

# 闲置自动行为（秒）
IDLE_SLEEP_SEC  = 1800   # 静止多久后播 sleep
IDLE_REMIND_SEC = 120  # 静止多久后播 remind 并说话
IDLE_WALK_SEC   = 45   # 静止多久后随机走动

# ── 图集加载 ──────────────────────────────────────────────────────────
def load_atlas(tex_json_path, tex_png_path):
    with open(tex_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    atlas = Image.open(tex_png_path).convert("RGBA")
    regions = {}
    for sub in data.get("SubTexture", []):
        name = sub["name"]
        x, y, w, h = sub["x"], sub["y"], sub["width"], sub["height"]
        regions[name] = atlas.crop((x, y, x + w, y + h))
    print(f"[OK] 图集加载，共 {len(regions)} 个子图")
    return regions

# ── 骨骼世界坐标 ──────────────────────────────────────────────────────
def build_world_transforms(armature, clip, frame):
    bone_map = {b.name: b for b in armature.bones}
    cache = {}

    def get_world(name):
        if name in cache:
            return cache[name]
        bone = bone_map.get(name)
        if bone is None:
            cache[name] = (0.0, 0.0, 0.0)
            return cache[name]
        lx   = bone.transform.x
        ly   = bone.transform.y
        lrot = bone.transform.rotation
        anim = dragonbones.get_bone_transform_at(clip, name, frame)
        lx += anim.x; ly += anim.y; lrot += anim.rotation
        if bone.parent is None or bone.parent in IK_BONES:
            cache[name] = (lx, ly, lrot)
        else:
            px, py, prot = get_world(bone.parent)
            rad = math.radians(prot)
            wx = px + lx * math.cos(rad) - ly * math.sin(rad)
            wy = py + lx * math.sin(rad) + ly * math.cos(rad)
            cache[name] = (wx, wy, prot + lrot)
        return cache[name]

    for bone in armature.bones:
        if bone.name not in IK_BONES:
            get_world(bone.name)
    return cache

# ── 合成单帧 ─────────────────────────────────────────────────────────
def render_frame(armature, clip, frame, regions,
                 canvas_w, canvas_h, scale, off_x, off_y,
                 _resize_cache=None, _rotate_cache=None):
    if _resize_cache is None: _resize_cache = {}
    if _rotate_cache is None: _rotate_cache = {}

    canvas   = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    anchor_x = canvas_w // 2 + off_x
    anchor_y = off_y

    skin        = armature.skins.get("default", {})
    skin_xforms = armature.skins.get("default__transforms", {})
    world       = build_world_transforms(armature, clip, frame)
    scale_int   = round(scale * 1000)

    for slot in armature.slots:
        displays = skin.get(slot.name, [])
        disp_xfs = skin_xforms.get(slot.name, [])
        if not displays:
            continue

        display_idx = 0
        for sf in clip.slot_timelines.get(slot.name, []):
            if sf.frame <= frame:
                display_idx = sf.value
        if display_idx < 0 or display_idx >= len(displays):
            continue

        img_name = displays[display_idx]
        piece    = regions.get(img_name)
        if piece is None:
            continue

        wx, wy, wrot = world.get(slot.bone, (0.0, 0.0, 0.0))
        dxf = disp_xfs[display_idx] if display_idx < len(disp_xfs) else None
        if dxf is not None:
            rad = math.radians(wrot)
            wx = wx + dxf.x * math.cos(rad) - dxf.y * math.sin(rad)
            wy = wy + dxf.x * math.sin(rad) + dxf.y * math.cos(rad)
            img_rot = wrot + dxf.rotation
        else:
            img_rot = wrot

        rkey = (img_name, scale_int)
        if rkey not in _resize_cache:
            new_w = max(1, int(piece.width  * scale))
            new_h = max(1, int(piece.height * scale))
            _resize_cache[rkey] = piece.resize((new_w, new_h), Image.LANCZOS)
        piece_s = _resize_cache[rkey]

        if img_rot != 0:
            rot_key = round(img_rot * 2) / 2
            pkey = (img_name, scale_int, rot_key)
            if pkey not in _rotate_cache:
                _rotate_cache[pkey] = piece_s.rotate(
                    -rot_key, expand=True, resample=Image.BICUBIC)
            piece_s = _rotate_cache[pkey]

        px = int(anchor_x + wx * scale - piece_s.width  // 2)
        py = int(anchor_y + wy * scale - piece_s.height // 2)
        canvas.paste(piece_s, (px, py), piece_s)

    return canvas

# ── 预渲染整段动画 ────────────────────────────────────────────────────
def prebake_clip(armature, clip, regions,
                 canvas_w, canvas_h, scale, off_x, off_y,
                 progress_cb=None):
    resize_cache = {}
    rotate_cache = {}
    frames        = []
    frames_mirror = []
    total  = clip.duration

    for f in range(total):
        img = render_frame(
            armature, clip, f, regions,
            canvas_w, canvas_h, scale, off_x, off_y,
            resize_cache, rotate_cache,
        )
        frames.append(ImageTk.PhotoImage(img))
        # 水平翻转作为镜像帧
        frames_mirror.append(ImageTk.PhotoImage(img.transpose(Image.FLIP_LEFT_RIGHT)))
        if progress_cb:
            progress_cb(f + 1, total)

    print(f"[预渲染] {total} 帧完成，"
          f"resize缓存 {len(resize_cache)} 条，"
          f"rotate缓存 {len(rotate_cache)} 条")
    return frames, frames_mirror


# ══════════════════════════════════════════════════════════════════════
# AI 对话窗口
# ══════════════════════════════════════════════════════════════════════
# ── 窗口圆角（Windows DWM / macOS / Linux fallback） ─────────────────
def _apply_round_corners(win, radius: int = 12):
    """尽力为 Toplevel 窗口设置圆角，不支持时静默跳过。"""
    try:
        import platform
        if platform.system() == "Windows":
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
            # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 33,
                ctypes.byref(ctypes.c_int(2)),
                ctypes.sizeof(ctypes.c_int)
            )
    except Exception:
        pass   # 非 Windows 或旧版系统静默忽略


class ChatWindow:
    """点击桌宠弹出的对话框，调用 Gemini API 并把回复显示在气泡里"""

    # ── 配色主题（莫兰迪粉紫） ─────────────────────────────────────────
    C_BG        = "#F2E6CE"   # 窗口背景
    C_HEADER    = "#E0D8B8"   # 标题栏背景
    C_ACCENT    = "#6E8B74"   # 强调色（发送按钮等）
    C_ACCENT_D  = "#5a7460"   # 强调色深（hover）
    C_LOG_BG    = "#F5F0E0"   # 聊天区背景
    C_USER_BG   = "#d8e8d0"   # 用户气泡背景
    C_AI_BG     = "#FDFAF2"   # AI 气泡背景
    C_USER_FG   = "#2d4a32"   # 用户文字
    C_AI_FG     = "#2d4a32"   # AI 文字
    C_INPUT_BG  = "#FDFAF2"   # 输入框背景
    C_BORDER    = "#C8C0A0"   # 边框色
    C_STATUS    = "#7a9070"   # 状态文字

    def __init__(self, pet: "PetWindow"):
        self.pet      = pet
        self._history = []

        self.win = tk.Toplevel(pet.root)
        self.win.overrideredirect(True)
        self.win.wm_attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.configure(bg=self.C_BG)
        self.win.after(50, lambda: _apply_round_corners(self.win))

        # ── 顶部标题栏 ─────────────────────────────────────────────────
        header = tk.Frame(self.win, bg=self.C_HEADER, height=42)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="💬  和艾薇尔说话",
            bg=self.C_HEADER, fg="#2d4a32",
            font=("Microsoft YaHei", 11, "bold"),
        ).pack(side="left", padx=14, pady=8)
        tk.Button(
            header, text="✕", bg=self.C_HEADER, fg="#6E8B74",
            bd=0, relief="flat", font=("", 11),
            activebackground="#C8C0A0", activeforeground="#2d4a32",
            cursor="hand2", command=self.hide,
        ).pack(side="right", padx=10)

        # 拖拽支持（overrideredirect 去掉了系统标题栏后需要手动实现）
        self._drag_ox = 0
        self._drag_oy = 0
        def _on_header_press(e):
            self._drag_ox = e.x_root - self.win.winfo_x()
            self._drag_oy = e.y_root - self.win.winfo_y()
        def _on_header_drag(e):
            self.win.geometry(f"+{e.x_root - self._drag_ox}+{e.y_root - self._drag_oy}")
        header.bind("<ButtonPress-1>",   _on_header_press)
        header.bind("<B1-Motion>",       _on_header_drag)
        for child in header.winfo_children():
            child.bind("<ButtonPress-1>", _on_header_press)
            child.bind("<B1-Motion>",     _on_header_drag)

        # 分隔线
        tk.Frame(self.win, bg=self.C_BORDER, height=1).pack(fill="x")

        # ── 聊天记录区 ─────────────────────────────────────────────────
        log_frame = tk.Frame(self.win, bg=self.C_LOG_BG)
        log_frame.pack(fill="both", expand=True, padx=0, pady=0)

        self._log = scrolledtext.ScrolledText(
            log_frame, wrap="word", state="disabled",
            font=("Microsoft YaHei", 10), height=12, width=36,
            bg=self.C_LOG_BG, fg="#2d3a28",
            relief="flat", bd=0,
            selectbackground=self.C_ACCENT,
            padx=10, pady=10,
        )
        self._log.pack(fill="both", expand=True, padx=0, pady=0)

        # 配置聊天气泡样式标签
        self._log.tag_configure(
            "user", foreground=self.C_USER_FG,
            font=("Microsoft YaHei", 10),
            lmargin1=40, lmargin2=40, rmargin=8,
            spacing1=6, spacing3=4,
        )
        self._log.tag_configure(
            "user_name", foreground=self.C_ACCENT,
            font=("Microsoft YaHei", 8, "bold"),
            lmargin1=40, rmargin=8, spacing1=8,
        )
        self._log.tag_configure(
            "ai", foreground=self.C_AI_FG,
            font=("Microsoft YaHei", 10),
            lmargin1=8, lmargin2=8, rmargin=40,
            spacing1=4, spacing3=4,
        )
        self._log.tag_configure(
            "ai_name", foreground="#6E8B74",
            font=("Microsoft YaHei", 8, "bold"),
            lmargin1=8, rmargin=40, spacing1=8,
        )

        # 分隔线
        tk.Frame(self.win, bg=self.C_BORDER, height=1).pack(fill="x")

        # ── 输入区 ─────────────────────────────────────────────────────
        input_area = tk.Frame(self.win, bg=self.C_BG, pady=10)
        input_area.pack(fill="x", padx=12)

        entry_frame = tk.Frame(
            input_area, bg=self.C_INPUT_BG,
            highlightbackground=self.C_BORDER,
            highlightthickness=1,
        )
        entry_frame.pack(fill="x", pady=(0, 6))

        self._entry = tk.Entry(
            entry_frame,
            font=("Microsoft YaHei", 10),
            bg=self.C_INPUT_BG, fg="#2d3a28",
            relief="flat", bd=6,
            insertbackground=self.C_ACCENT,
        )
        self._entry.pack(side="left", fill="x", expand=True)
        self._entry.bind("<Return>", lambda e: self._send())
        self._entry.bind("<FocusIn>",  lambda e: entry_frame.config(highlightbackground=self.C_ACCENT))
        self._entry.bind("<FocusOut>", lambda e: entry_frame.config(highlightbackground=self.C_BORDER))

        self._send_btn = tk.Button(
            entry_frame, text="发送 ↵",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 9, "bold"),
            relief="flat", bd=0, padx=12, pady=6,
            activebackground=self.C_ACCENT_D, activeforeground="#FDFAF2",
            cursor="hand2", command=self._send,
        )
        self._send_btn.pack(side="right")

        # ── 状态栏 ─────────────────────────────────────────────────────
        self._status = tk.Label(
            input_area, text="", fg=self.C_STATUS,
            font=("Microsoft YaHei", 8), bg=self.C_BG,
        )
        self._status.pack(pady=(0, 2))

        self.win.withdraw()

    def show(self):
        px = self.pet.root.winfo_x() + self.pet.win_w + 8
        py = self.pet.root.winfo_y()
        self.win.geometry(f"320x420+{px}+{py}")
        self.win.deiconify()
        self.win.lift()
        self._entry.focus_set()

    def hide(self):
        self.win.withdraw()

    def _append_log(self, who: str, text: str):
        self._log.config(state="normal")
        if who == "你":
            self._log.insert("end", f"你\n", "user_name")
            self._log.insert("end", f"{text}\n\n", "user")
        else:
            self._log.insert("end", f"✨ 艾薇尔\n", "ai_name")
            self._log.insert("end", f"{text}\n\n", "ai")
        self._log.see("end")
        self._log.config(state="disabled")

    def _send(self):
        text = self._entry.get().strip()
        if not text:
            return
        self._entry.delete(0, "end")
        self._append_log("你", text)
        self._status.config(text="✨ 艾薇尔正在思考…")
        self._send_btn.config(state="disabled", bg="#9ab8a0")
        self.win.update_idletasks()

        # 在后台线程调用 API，避免卡界面
        import threading
        threading.Thread(target=self._call_api, args=(text,), daemon=True).start()

    def _call_api(self, user_text: str):
        try:
            from openai import OpenAI
            if not ZHIPU_API_KEY:
                reply = "还没有设置 API Key 哦，请在 main.py 顶部填入 ZHIPU_API_KEY ～"
            else:
                client = OpenAI(
                    api_key=ZHIPU_API_KEY,
                    base_url="https://open.bigmodel.cn/api/paas/v4/"
                )
                self._history.append({"role": "user", "content": user_text})
                history = self._history[-AI_HISTORY_MAX * 2:]
                response = client.chat.completions.create(
                    model="glm-4-flash",
                    messages=[{"role": "system", "content": AI_SYSTEM_PROMPT}] + history,
                )
                reply = response.choices[0].message.content.strip()
                self._history.append({"role": "assistant", "content": reply})
        except Exception as e:
            reply = f"出错了：{e}"

        # 回到主线程更新 UI
        self.pet.root.after(0, lambda: self._on_reply(reply))

    def _on_reply(self, reply: str):
        self._status.config(text="")
        self._send_btn.config(state="normal", bg=ChatWindow.C_ACCENT)
        self._append_log("她", reply)
        # 气泡显示回复，播 talk 动画
        self.pet.show_bubble(reply, timeout_ms=6000)
        self.pet.play_anim("talk", once=True)


# ══════════════════════════════════════════════════════════════════════
# 气泡提示（贴在桌宠旁边，自动消失）
# ══════════════════════════════════════════════════════════════════════
class BubbleWindow:
    """在桌宠旁边显示一个圆角气泡，timeout_ms 后自动消失（0 = 不消失）"""

    def __init__(self, root: tk.Tk):
        self._root   = root
        self._win    = None
        self._after  = None

    def show(self, text: str, pet_x: int, pet_y: int,
             pet_w: int, timeout_ms: int = 4000):
        self._cancel()
        if self._win:
            self._win.destroy()

        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        win.wm_attributes("-topmost", True)
        try:
            win.wm_attributes("-transparentcolor", "#f0f0f0")
        except Exception:
            pass

        # 外框（模拟圆角阴影效果）
        outer = tk.Frame(win, bg="#c0d0b8", padx=1, pady=1)
        outer.pack()

        lbl = tk.Label(
            outer, text=text,
            bg="#EEF3E8", fg="#2d4a32",
            font=("Microsoft YaHei", 10),
            wraplength=200, justify="left",
            padx=14, pady=10,
            relief="flat", bd=0,
        )
        lbl.pack()

        # 小尾巴（三角形用unicode近似）
        tk.Label(outer, text="▼", bg="#c0d0b8", fg="#c0d0b8",
                 font=("", 6), pady=0).pack()

        win.update_idletasks()

        bw = win.winfo_width()
        bh = win.winfo_height()
        sw = self._root.winfo_screenwidth()
        bx = pet_x + pet_w + 8
        if bx + bw > sw:
            bx = pet_x - bw - 8
        by = pet_y + 20
        win.geometry(f"+{bx}+{by}")

        self._win = win
        lbl.bind("<Button-1>", lambda e: self.hide())
        outer.bind("<Button-1>", lambda e: self.hide())

        if timeout_ms > 0:
            self._after = self._root.after(timeout_ms, self.hide)

    def hide(self):
        self._cancel()
        if self._win:
            self._win.destroy()
            self._win = None

    def _cancel(self):
        if self._after:
            self._root.after_cancel(self._after)
            self._after = None


# ══════════════════════════════════════════════════════════════════════
# 番茄钟 + 记事本 面板
# ══════════════════════════════════════════════════════════════════════
class PomodoroPanel:
    """
    番茄钟：工作 / 短休 / 长休三种时长，倒计时结束由 pet 弹气泡提醒。
    记事本：多行文本，支持保存到本地文件。
    """
    NOTES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.txt")

    # 预设时长（分钟）
    PRESETS = [
        ("🍅 25 分钟专注", 25),
        ("☕  5 分钟短休",  5),
        ("🌿 15 分钟长休", 15),
    ]

    # ── 配色 ──────────────────────────────────────────────────────────
    C_BG      = "#F2E6CE"
    C_HDR     = "#E0D8B8"
    C_ACCENT  = "#6E8B74"
    C_TIMER   = "#7a3a20"
    C_GREEN   = "#6E8B74"
    C_ORANGE  = "#c8860a"
    C_BORDER  = "#C8C0A0"
    C_FG      = "#2d4a32"
    C_MUTED   = "#7a9070"

    def __init__(self, pet: "PetWindow"):
        self.pet      = pet
        self._remain  = 0
        self._running = False
        self._after_id = None

        self.win = tk.Toplevel(pet.root)
        self.win.overrideredirect(True)
        self.win.wm_attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.configure(bg=self.C_BG)
        self.win.after(50, lambda: _apply_round_corners(self.win))
        self.win.resizable(True, True)

        # ── 顶部标题栏 ─────────────────────────────────────────────────
        header = tk.Frame(self.win, bg=self.C_HDR, height=42)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="🍅  番茄钟 & 📝 记事本",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 11, "bold"),
        ).pack(side="left", padx=14, pady=8)
        tk.Button(
            header, text="✕", bg=self.C_HDR, fg=self.C_ACCENT,
            bd=0, relief="flat", font=("", 11),
            activebackground=self.C_BORDER, cursor="hand2",
            command=self.hide,
        ).pack(side="right", padx=10)
        tk.Frame(self.win, bg=self.C_BORDER, height=1).pack(fill="x")

        # 拖拽支持
        self._drag_ox = 0; self._drag_oy = 0
        def _on_hdr_press(e, w=self.win):
            self._drag_ox = e.x_root - w.winfo_x()
            self._drag_oy = e.y_root - w.winfo_y()
        def _on_hdr_drag(e, w=self.win):
            w.geometry(f"+{e.x_root - self._drag_ox}+{e.y_root - self._drag_oy}")
        for _dw in [header] + header.winfo_children():
            _dw.bind("<ButtonPress-1>", _on_hdr_press)
            _dw.bind("<B1-Motion>",     _on_hdr_drag)


        # ── Notebook ──────────────────────────────────────────────────
        style = ttk.Style()
        style.configure("Pastel.TNotebook",
                        background=self.C_BG, borderwidth=0)
        style.configure("Pastel.TNotebook.Tab",
                        background=self.C_HDR, foreground=self.C_FG,
                        font=("Microsoft YaHei", 9),
                        padding=[12, 5])
        style.map("Pastel.TNotebook.Tab",
                  background=[("selected", self.C_BG)],
                  foreground=[("selected", self.C_FG)])

        nb = ttk.Notebook(self.win, style="Pastel.TNotebook")
        nb.pack(fill="both", expand=True, padx=0, pady=0)

        # ── Tab 1：番茄钟 ──────────────────────────────────────────────
        f1 = tk.Frame(nb, bg=self.C_BG, padx=18, pady=16)
        nb.add(f1, text="  🍅 番茄钟  ")

        # 大计时数字
        self._time_var = tk.StringVar(value="25:00")
        timer_frame = tk.Frame(f1, bg=self.C_BG)
        timer_frame.pack(pady=(0, 4))
        tk.Label(
            timer_frame, textvariable=self._time_var,
            font=("Courier", 44, "bold"), fg=self.C_TIMER,
            bg=self.C_BG,
        ).pack()

        # 状态文字
        self._status_var = tk.StringVar(value="准备开始")
        tk.Label(
            f1, textvariable=self._status_var,
            font=("Microsoft YaHei", 10), fg=self.C_MUTED,
            bg=self.C_BG,
        ).pack(pady=(0, 12))

        # 预设按钮
        preset_frame = tk.Frame(f1, bg=self.C_BG)
        preset_frame.pack(pady=(0, 10))
        for label, minutes in self.PRESETS:
            btn = tk.Button(
                preset_frame, text=label,
                bg=self.C_HDR, fg=self.C_FG,
                font=("Microsoft YaHei", 9),
                relief="flat", bd=0, padx=10, pady=6,
                activebackground=self.C_BORDER,
                cursor="hand2",
                command=lambda m=minutes: self._load_preset(m),
            )
            btn.pack(side="left", padx=3)

        # 分隔线
        tk.Frame(f1, bg=self.C_BORDER, height=1).pack(fill="x", pady=8)

        # 自定义分钟数
        custom_frame = tk.Frame(f1, bg=self.C_BG)
        custom_frame.pack(pady=(0, 12))
        tk.Label(custom_frame, text="自定义：",
                 bg=self.C_BG, fg=self.C_FG,
                 font=("Microsoft YaHei", 9)).pack(side="left")
        self._custom_var = tk.StringVar(value="25")
        entry_cf = tk.Frame(custom_frame, bg=self.C_BG,
                            highlightbackground=self.C_BORDER,
                            highlightthickness=1)
        entry_cf.pack(side="left", padx=6)
        tk.Entry(
            entry_cf, textvariable=self._custom_var, width=4,
            font=("Microsoft YaHei", 10), relief="flat", bd=4,
            bg="#FDFAF2", fg=self.C_FG,
        ).pack()
        tk.Label(custom_frame, text="分钟",
                 bg=self.C_BG, fg=self.C_FG,
                 font=("Microsoft YaHei", 9)).pack(side="left")
        tk.Button(
            custom_frame, text="设置",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 9), relief="flat", bd=0,
            padx=10, pady=4, cursor="hand2",
            activebackground="#5a7460",
            command=self._load_custom,
        ).pack(side="left", padx=(8, 0))

        # 控制按钮
        btn_frame = tk.Frame(f1, bg=self.C_BG)
        btn_frame.pack(pady=(4, 0))
        self._btn_start = tk.Button(
            btn_frame, text="▶  开始", width=10,
            bg=self.C_GREEN, fg="#FDFAF2",
            font=("Microsoft YaHei", 10, "bold"),
            relief="flat", bd=0, padx=14, pady=8,
            activebackground="#5a7460", cursor="hand2",
            command=self._toggle,
        )
        self._btn_start.pack(side="left", padx=6)
        tk.Button(
            btn_frame, text="↺  重置", width=10,
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 10),
            relief="flat", bd=0, padx=14, pady=8,
            activebackground=self.C_BORDER, cursor="hand2",
            command=self._reset,
        ).pack(side="left", padx=6)

        # ── Tab 2：记事本 ──────────────────────────────────────────────
        f2 = tk.Frame(nb, bg=self.C_BG, padx=10, pady=10)
        nb.add(f2, text="  📝 记事本  ")

        self._text = scrolledtext.ScrolledText(
            f2, wrap="word",
            font=("Microsoft YaHei", 10),
            height=14, undo=True,
            bg="#FDFAF2", fg="#2d3a28",
            relief="flat", bd=0,
            selectbackground=self.C_ACCENT,
            padx=8, pady=8,
        )
        self._text.pack(fill="both", expand=True)

        tk.Frame(f2, bg=self.C_BORDER, height=1).pack(fill="x", pady=(6, 6))

        btn2 = tk.Frame(f2, bg=self.C_BG)
        btn2.pack(fill="x")
        tk.Button(
            btn2, text="💾 保存",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 9), relief="flat", bd=0,
            padx=12, pady=5, cursor="hand2",
            activebackground="#5a7460",
            command=self._save_notes,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            btn2, text="🗑 清空",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 9), relief="flat", bd=0,
            padx=12, pady=5, cursor="hand2",
            activebackground=self.C_BORDER,
            command=self._clear_notes,
        ).pack(side="left")
        self._note_status = tk.Label(
            btn2, text="", fg=self.C_MUTED,
            font=("Microsoft YaHei", 8), bg=self.C_BG,
        )
        self._note_status.pack(side="left", padx=10)

        # ── Tab 3：提醒 ────────────────────────────────────────────────
        f3 = tk.Frame(nb, bg=self.C_BG, padx=10, pady=10)
        nb.add(f3, text="  ⏰ 提醒  ")

        # 输入区
        input_card = tk.Frame(f3, bg=self.C_HDR, padx=10, pady=10)
        input_card.pack(fill="x", pady=(0, 10))

        tk.Label(input_card, text="要做的事", bg=self.C_HDR, fg=self.C_FG,
                 font=("Microsoft YaHei", 9, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 4))

        task_entry_frame = tk.Frame(input_card, bg="#FDFAF2",
                                    highlightbackground=self.C_BORDER,
                                    highlightthickness=1)
        task_entry_frame.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        self._remind_task = tk.Entry(
            task_entry_frame, font=("Microsoft YaHei", 10),
            bg="#FDFAF2", fg="#333", relief="flat", bd=6,
            insertbackground=self.C_ACCENT,
        )
        self._remind_task.pack(fill="x")
        self._remind_task.insert(0, "例：喝水、站起来活动一下…")
        self._remind_task.bind("<FocusIn>",  self._task_focus_in)
        self._remind_task.bind("<FocusOut>", self._task_focus_out)

        tk.Label(input_card, text="提醒时间", bg=self.C_HDR, fg=self.C_FG,
                 font=("Microsoft YaHei", 9, "bold")).grid(
            row=2, column=0, sticky="w", pady=(0, 4))

        time_row = tk.Frame(input_card, bg=self.C_HDR)
        time_row.grid(row=3, column=0, columnspan=4, sticky="w", pady=(0, 4))

        # 小时 Spinbox
        self._remind_h = tk.Spinbox(
            time_row, from_=0, to=23, width=3, format="%02.0f",
            font=("Microsoft YaHei", 12, "bold"),
            bg="#FDFAF2", fg=self.C_FG, relief="flat",
            buttonbackground=self.C_HDR,
            justify="center",
        )
        self._remind_h.pack(side="left")
        self._remind_h.delete(0, "end")
        self._remind_h.insert(0, f"{time.localtime().tm_hour:02d}")

        tk.Label(time_row, text=" : ", bg=self.C_HDR, fg=self.C_FG,
                 font=("Microsoft YaHei", 14, "bold")).pack(side="left")

        # 分钟 Spinbox
        self._remind_m = tk.Spinbox(
            time_row, from_=0, to=59, width=3, format="%02.0f",
            font=("Microsoft YaHei", 12, "bold"),
            bg="#FDFAF2", fg=self.C_FG, relief="flat",
            buttonbackground=self.C_HDR,
            justify="center",
        )
        self._remind_m.pack(side="left")
        self._remind_m.delete(0, "end")
        self._remind_m.insert(0, f"{time.localtime().tm_min:02d}")

        tk.Label(time_row, text="  （24小时制）", bg=self.C_HDR, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 8)).pack(side="left")

        # 添加按钮
        tk.Button(
            input_card, text="＋ 添加提醒",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 9, "bold"),
            relief="flat", bd=0, padx=14, pady=6,
            activebackground="#5a7460", cursor="hand2",
            command=self._add_reminder,
        ).grid(row=4, column=0, columnspan=4, pady=(8, 0), sticky="ew")
        input_card.columnconfigure(0, weight=1)

        # 提醒列表
        tk.Label(f3, text="已设置的提醒", bg=self.C_BG, fg=self.C_FG,
                 font=("Microsoft YaHei", 9, "bold")).pack(anchor="w")

        list_frame = tk.Frame(f3, bg="#FDFAF2",
                              highlightbackground=self.C_BORDER,
                              highlightthickness=1)
        list_frame.pack(fill="both", expand=True, pady=(4, 0))

        self._remind_listbox = tk.Listbox(
            list_frame,
            font=("Microsoft YaHei", 9),
            bg="#FDFAF2", fg=self.C_FG,
            selectbackground=self.C_ACCENT, selectforeground="#FDFAF2",
            relief="flat", bd=0,
            activestyle="none",
        )
        self._remind_listbox.pack(side="left", fill="both", expand=True)

        sb = tk.Scrollbar(list_frame, orient="vertical",
                          command=self._remind_listbox.yview)
        sb.pack(side="right", fill="y")
        self._remind_listbox.config(yscrollcommand=sb.set)

        # 删除按钮
        tk.Button(
            f3, text="🗑 删除选中",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 9), relief="flat", bd=0,
            padx=12, pady=5, cursor="hand2",
            activebackground=self.C_BORDER,
            command=self._delete_reminder,
        ).pack(anchor="e", pady=(6, 0))

        # 提醒数据：list of {"time": "HH:MM", "task": str, "fired": bool}
        self._reminders = []
        self._load_reminders()
        self._check_reminders()   # 启动轮询

        self._load_notes()
        self._load_preset(25)
        self.win.withdraw()

    # ── 番茄钟逻辑 ────────────────────────────────────────────────────
    def _load_preset(self, minutes: int):
        self._reset()
        self._remain = minutes * 60
        self._refresh_display()
        label = next((l for l, m in self.PRESETS if m == minutes), f"{minutes} 分钟")
        self._status_var.set(f"已加载：{label.strip()}")

    def _load_custom(self):
        try:
            m = max(1, min(999, int(self._custom_var.get())))
        except ValueError:
            m = 25
        self._load_preset(m)

    def _toggle(self):
        if self._running:
            self._pause()
        else:
            self._start()

    def _start(self):
        if self._remain <= 0:
            return
        self._running = True
        self._btn_start.config(text="⏸  暂停", bg=PomodoroPanel.C_ORANGE)
        self._status_var.set("🍅 专注中…")
        # 播放 talk 动画鼓励一下
        self.pet._touch_active()
        self.pet.play_anim("talk", once=True)
        self._tick()

    def _pause(self):
        self._running = False
        if self._after_id:
            self.pet.root.after_cancel(self._after_id)
            self._after_id = None
        self._btn_start.config(text="▶  继续", bg=PomodoroPanel.C_GREEN)
        self._status_var.set("⏸ 已暂停")

    def _reset(self):
        self._running = False
        if self._after_id:
            self.pet.root.after_cancel(self._after_id)
            self._after_id = None
        self._btn_start.config(text="▶  开始", bg=PomodoroPanel.C_GREEN)
        self._status_var.set("准备开始")

    def _tick(self):
        if not self._running:
            return
        if self._remain <= 0:
            self._finish()
            return
        self._remain -= 1
        self._refresh_display()
        self._after_id = self.pet.root.after(1000, self._tick)

    def _finish(self):
        self._running = False
        self._btn_start.config(text="▶  开始", bg=PomodoroPanel.C_GREEN)
        self._status_var.set("✅ 完成！")
        # 让桌宠弹气泡 + 播放 happy 动画庆祝
        def show_bubble_after():
            self.pet.show_bubble("⏰ 时间到！\n休息一下吧～", timeout_ms=0)
        self.pet._touch_active()
        self.pet.play_anim("happy", once=True, on_done=show_bubble_after)

    def _refresh_display(self):
        m, s = divmod(self._remain, 60)
        self._time_var.set(f"{m:02d}:{s:02d}")

    # ── 记事本逻辑 ────────────────────────────────────────────────────
    def _load_notes(self):
        if os.path.exists(self.NOTES_FILE):
            try:
                with open(self.NOTES_FILE, "r", encoding="utf-8") as f:
                    self._text.insert("1.0", f.read())
            except Exception:
                pass

    def _save_notes(self):
        try:
            with open(self.NOTES_FILE, "w", encoding="utf-8") as f:
                f.write(self._text.get("1.0", "end-1c"))
            self._note_status.config(text="已保存 ✓")
            self.pet.root.after(2000,
                lambda: self._note_status.config(text=""))
        except Exception as e:
            self._note_status.config(text=f"保存失败：{e}")

    def _clear_notes(self):
        self._text.delete("1.0", "end")
        self._note_status.config(text="")

    # ── 提醒逻辑 ─────────────────────────────────────────────────────
    REMINDERS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reminders.json")

    _TASK_PLACEHOLDER = "例：喝水、站起来活动一下…"

    def _task_focus_in(self, event):
        if self._remind_task.get() == self._TASK_PLACEHOLDER:
            self._remind_task.delete(0, "end")
            self._remind_task.config(fg="#333")

    def _task_focus_out(self, event):
        if not self._remind_task.get().strip():
            self._remind_task.insert(0, self._TASK_PLACEHOLDER)
            self._remind_task.config(fg=self.C_MUTED)

    def _add_reminder(self):
        task = self._remind_task.get().strip()
        if not task or task == self._TASK_PLACEHOLDER:
            return
        try:
            h = int(self._remind_h.get())
            m = int(self._remind_m.get())
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
        except ValueError:
            return

        t_str = f"{h:02d}:{m:02d}"
        entry = {"time": t_str, "task": task, "fired": False}
        self._reminders.append(entry)
        self._refresh_listbox()
        self._save_reminders()

        # 清空输入
        self._remind_task.delete(0, "end")
        self._remind_task.insert(0, self._TASK_PLACEHOLDER)
        self._remind_task.config(fg=self.C_MUTED)

    def _delete_reminder(self):
        sel = self._remind_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        del self._reminders[idx]
        self._refresh_listbox()
        self._save_reminders()

    def _refresh_listbox(self):
        self._remind_listbox.delete(0, "end")
        for r in self._reminders:
            done = " ✓" if r.get("fired") else ""
            self._remind_listbox.insert("end", f"  {r['time']}  {r['task']}{done}")
            if r.get("fired"):
                self._remind_listbox.itemconfig("end", fg=self.C_MUTED)

    def _check_reminders(self):
        now = time.localtime()
        now_str = f"{now.tm_hour:02d}:{now.tm_min:02d}"
        changed = False
        for r in self._reminders:
            if not r.get("fired") and r["time"] == now_str:
                r["fired"] = True
                changed = True
                task = r["task"]
                self.pet.show_bubble(f"⏰ 该做啦！\n{task}", timeout_ms=0)
                self.pet._touch_active()
                self.pet.play_anim("remind", once=True)
        if changed:
            self._refresh_listbox()
            self._save_reminders()
        # 每 20 秒检查一次（在整分钟附近加密检查也可，但 20s 够用）
        self.pet.root.after(20_000, self._check_reminders)

    def _save_reminders(self):
        try:
            with open(self.REMINDERS_FILE, "w", encoding="utf-8") as f:
                json.dump(self._reminders, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _load_reminders(self):
        if os.path.exists(self.REMINDERS_FILE):
            try:
                with open(self.REMINDERS_FILE, "r", encoding="utf-8") as f:
                    self._reminders = json.load(f)
            except Exception:
                self._reminders = []
        else:
            self._reminders = []
        self._refresh_listbox()

    # ── 窗口控制 ──────────────────────────────────────────────────────
    def show(self):
        px = self.pet.root.winfo_x() + self.pet.win_w + 8
        py = self.pet.root.winfo_y()
        self.win.geometry(f"360x480+{px}+{py}")
        self.win.deiconify()
        self.win.lift()

    def hide(self):
        self.win.withdraw()


# ══════════════════════════════════════════════════════════════════════
# 🎮 游戏面板
# ══════════════════════════════════════════════════════════════════════
class GamesPanel:
    """
    小游戏合集：猜数字 + 限时点击挑战。
    与艾薇尔互动，风格统一。
    """

    C_BG     = "#F2E6CE"
    C_HDR    = "#E0D8B8"
    C_ACCENT = "#6E8B74"
    C_ACCENT_D = "#5a7460"
    C_FG     = "#2d4a32"
    C_MUTED  = "#7a9070"
    C_BORDER = "#C8C0A0"
    C_GREEN  = "#6E8B74"
    C_RED    = "#8a3a2a"
    C_GOLD   = "#b8860b"

    def __init__(self, pet: "PetWindow"):
        self.pet = pet

        self.win = tk.Toplevel(pet.root)
        self.win.overrideredirect(True)
        self.win.wm_attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.configure(bg=self.C_BG)
        self.win.after(50, lambda: _apply_round_corners(self.win))

        # ── 标题栏 ─────────────────────────────────────────────────────
        header = tk.Frame(self.win, bg=self.C_HDR, height=42)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="🎮  艾薇尔的小游戏",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 11, "bold"),
        ).pack(side="left", padx=14, pady=8)
        tk.Button(
            header, text="✕", bg=self.C_HDR, fg=self.C_ACCENT,
            bd=0, relief="flat", font=("", 11),
            activebackground=self.C_BORDER, cursor="hand2",
            command=self.hide,
        ).pack(side="right", padx=10)
        tk.Frame(self.win, bg=self.C_BORDER, height=1).pack(fill="x")

        # 拖拽支持
        self._drag_ox = 0; self._drag_oy = 0
        def _on_hdr_press(e, w=self.win):
            self._drag_ox = e.x_root - w.winfo_x()
            self._drag_oy = e.y_root - w.winfo_y()
        def _on_hdr_drag(e, w=self.win):
            w.geometry(f"+{e.x_root - self._drag_ox}+{e.y_root - self._drag_oy}")
        for _dw in [header] + header.winfo_children():
            _dw.bind("<ButtonPress-1>", _on_hdr_press)
            _dw.bind("<B1-Motion>",     _on_hdr_drag)


        # ── Notebook ──────────────────────────────────────────────────
        style = ttk.Style()
        style.configure("Game.TNotebook",
                        background=self.C_BG, borderwidth=0)
        style.configure("Game.TNotebook.Tab",
                        background=self.C_HDR, foreground=self.C_FG,
                        font=("Microsoft YaHei", 9),
                        padding=[12, 5])
        style.map("Game.TNotebook.Tab",
                  background=[("selected", self.C_BG)],
                  foreground=[("selected", self.C_FG)])

        nb = ttk.Notebook(self.win, style="Game.TNotebook")
        nb.pack(fill="both", expand=True)

        # ── Tab 1：猜数字 ─────────────────────────────────────────────
        self._build_guess_tab(nb)

        # ── Tab 2：限时点击挑战 ───────────────────────────────────────
        self._build_click_tab(nb)

        # ── Tab 3：记忆翻牌 ───────────────────────────────────────────
        self._build_memory_tab(nb)

        self.win.withdraw()

    # ══════════════════════════════════════════════════════════════════
    # 猜数字
    # ══════════════════════════════════════════════════════════════════
    def _build_guess_tab(self, nb):
        import random
        f = tk.Frame(nb, bg=self.C_BG, padx=20, pady=16)
        nb.add(f, text="  🔢 猜数字  ")

        # 状态变量
        self._guess_secret  = tk.IntVar(value=0)
        self._guess_remain  = tk.IntVar(value=7)
        self._guess_active  = False

        # 标题说明
        tk.Label(f, text="艾薇尔心里有个 1–100 的数字\n你有 7 次机会猜出来哦～",
                 bg=self.C_BG, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 9), justify="center").pack(pady=(0, 10))

        # 剩余次数
        chances_frame = tk.Frame(f, bg=self.C_BG)
        chances_frame.pack()
        tk.Label(chances_frame, text="剩余机会：", bg=self.C_BG, fg=self.C_FG,
                 font=("Microsoft YaHei", 10)).pack(side="left")
        self._guess_chances_lbl = tk.Label(
            chances_frame, textvariable=self._guess_remain,
            bg=self.C_BG, fg=self.C_RED,
            font=("Microsoft YaHei", 14, "bold"))
        self._guess_chances_lbl.pack(side="left")

        # 输入区
        entry_frame = tk.Frame(f, bg=self.C_INPUT_BG if hasattr(self, "C_INPUT_BG") else "#FDFAF2",
                               highlightbackground=self.C_BORDER, highlightthickness=1)
        # fallback 白色背景
        entry_frame = tk.Frame(f, bg="#FDFAF2",
                               highlightbackground=self.C_BORDER, highlightthickness=1)
        entry_frame.pack(fill="x", pady=10)

        self._guess_var = tk.StringVar()
        self._guess_entry = tk.Entry(
            entry_frame, textvariable=self._guess_var,
            font=("Microsoft YaHei", 16, "bold"),
            bg="#FDFAF2", fg=self.C_FG,
            relief="flat", bd=8, justify="center",
            insertbackground=self.C_ACCENT,
        )
        self._guess_entry.pack(fill="x")
        self._guess_entry.bind("<Return>", lambda e: self._do_guess())

        # 提示区
        self._guess_hint = tk.Label(
            f, text="点击「开始」让艾薇尔想一个数字吧！",
            bg="#EEF3E8", fg=self.C_FG,
            font=("Microsoft YaHei", 10),
            wraplength=260, justify="center",
            padx=12, pady=10,
        )
        self._guess_hint.pack(fill="x", pady=(0, 10))

        # 历史记录
        tk.Label(f, text="猜测记录", bg=self.C_BG, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 8, "bold")).pack(anchor="w")
        hist_frame = tk.Frame(f, bg="#FDFAF2",
                              highlightbackground=self.C_BORDER, highlightthickness=1)
        hist_frame.pack(fill="x", pady=(2, 10))
        self._guess_history = tk.Text(
            hist_frame, height=4,
            font=("Microsoft YaHei", 9),
            bg="#FDFAF2", fg=self.C_FG,
            relief="flat", bd=6, state="disabled",
        )
        self._guess_history.pack(fill="x")

        # 按钮区
        btn_frame = tk.Frame(f, bg=self.C_BG)
        btn_frame.pack(fill="x")
        self._guess_start_btn = tk.Button(
            btn_frame, text="🎲 开始新游戏",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 10, "bold"),
            relief="flat", bd=0, padx=16, pady=8,
            activebackground=self.C_ACCENT_D, cursor="hand2",
            command=self._guess_start,
        )
        self._guess_start_btn.pack(side="left", padx=(0, 8))

        self._guess_submit_btn = tk.Button(
            btn_frame, text="✔ 确认猜测",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 10),
            relief="flat", bd=0, padx=16, pady=8,
            activebackground=self.C_BORDER, cursor="hand2",
            state="disabled",
            command=self._do_guess,
        )
        self._guess_submit_btn.pack(side="left")

    def _guess_start(self):
        import random
        secret = random.randint(1, 100)
        self._guess_secret.set(secret)
        self._guess_remain.set(7)
        self._guess_active = True
        self._guess_var.set("")
        self._guess_entry.config(state="normal")
        self._guess_submit_btn.config(state="normal", bg=self.C_HDR)
        self._guess_start_btn.config(text="🔄 重新开始")
        # 清历史
        self._guess_history.config(state="normal")
        self._guess_history.delete("1.0", "end")
        self._guess_history.config(state="disabled")
        self._guess_hint.config(text="我想好了！快来猜猜看吧～ 🎯", fg=self.C_FG)
        self.pet.show_bubble("我想好了～ 1到100哦，快来猜！💜", timeout_ms=3000)
        self.pet.play_anim("happy", once=True)
        self._guess_entry.focus_set()

    def _do_guess(self):
        if not self._guess_active:
            return
        raw = self._guess_var.get().strip()
        try:
            n = int(raw)
            if not (1 <= n <= 100):
                raise ValueError
        except ValueError:
            self._guess_hint.config(text="请输入 1~100 之间的整数哦～", fg=self.C_RED)
            return

        secret  = self._guess_secret.get()
        remain  = self._guess_remain.get() - 1
        self._guess_remain.set(remain)
        self._guess_var.set("")

        # 写历史
        self._guess_history.config(state="normal")
        if n < secret:
            mark = f"  {n}  →  太小啦 📉\n"
        elif n > secret:
            mark = f"  {n}  →  太大啦 📈\n"
        else:
            mark = f"  {n}  →  ✅ 猜中了！\n"
        self._guess_history.insert("end", mark)
        self._guess_history.see("end")
        self._guess_history.config(state="disabled")

        if n == secret:
            used = 7 - remain
            self._guess_hint.config(
                text=f"🎉 太棒了！你用了 {used} 次猜中了 {secret}！",
                fg=self.C_GREEN)
            self._end_guess()
            self.pet.show_bubble(f"哇！{used}次就猜中了{secret}！厉害～ 🎉", timeout_ms=5000)
            self.pet.play_anim("happy", once=True)
        elif remain <= 0:
            self._guess_hint.config(
                text=f"😢 机会用完了…答案是 {secret}。再来一局吧！",
                fg=self.C_RED)
            self._end_guess()
            self.pet.show_bubble(f"哎呀…答案是{secret}呢。没关系，再来！💜", timeout_ms=5000)
            self.pet.play_anim("talk", once=True)
        else:
            hint_txt = "太小啦，再大一点～ 📉" if n < secret else "太大啦，再小一点～ 📈"
            self._guess_hint.config(text=hint_txt, fg=self.C_FG)
            if remain <= 2:
                self.pet.show_bubble(f"只剩{remain}次机会了，加油！💜", timeout_ms=2500)

    def _end_guess(self):
        self._guess_active = False
        self._guess_submit_btn.config(state="disabled", bg=self.C_MUTED)
        self._guess_entry.config(state="disabled")
        self._guess_start_btn.config(text="🎲 再来一局")

    # ══════════════════════════════════════════════════════════════════
    # 限时点击挑战
    # ══════════════════════════════════════════════════════════════════
    def _build_click_tab(self, nb):
        f = tk.Frame(nb, bg=self.C_BG, padx=16, pady=14)
        nb.add(f, text="  👆 点击挑战  ")

        self._click_score   = 0
        self._click_running = False
        self._click_after   = None
        self._click_time    = 15   # 游戏时长（秒）
        self._click_remain  = self._click_time

        # 说明
        tk.Label(f, text=f"15 秒内尽可能多地点击下方按钮！",
                 bg=self.C_BG, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 9)).pack(pady=(0, 6))

        # 信息行
        info_frame = tk.Frame(f, bg=self.C_BG)
        info_frame.pack(fill="x", pady=(0, 8))

        # 计时
        tk.Label(info_frame, text="⏱", bg=self.C_BG, fg=self.C_FG,
                 font=("", 14)).pack(side="left")
        self._click_time_var = tk.StringVar(value="15")
        tk.Label(info_frame, textvariable=self._click_time_var,
                 bg=self.C_BG, fg=self.C_RED,
                 font=("Microsoft YaHei", 18, "bold"), width=3).pack(side="left")
        tk.Label(info_frame, text=" 秒", bg=self.C_BG, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 9)).pack(side="left", padx=(0, 20))

        # 分数
        tk.Label(info_frame, text="🖱", bg=self.C_BG, fg=self.C_FG,
                 font=("", 14)).pack(side="left")
        self._click_score_var = tk.StringVar(value="0")
        tk.Label(info_frame, textvariable=self._click_score_var,
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Microsoft YaHei", 18, "bold"), width=5).pack(side="left")
        tk.Label(info_frame, text="次", bg=self.C_BG, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 9)).pack(side="left")

        # 大点击按钮
        self._click_target_btn = tk.Button(
            f, text="👆\n点我！",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 20, "bold"),
            relief="flat", bd=0,
            activebackground=self.C_ACCENT_D,
            cursor="hand2", width=12, height=4,
            state="disabled",
            command=self._on_click_target,
        )
        self._click_target_btn.pack(pady=(0, 10))

        # 提示文字
        self._click_hint = tk.Label(
            f, text="准备好了就点「开始」吧～",
            bg="#EEF3E8", fg=self.C_FG,
            font=("Microsoft YaHei", 10),
            wraplength=260, justify="center",
            padx=12, pady=8,
        )
        self._click_hint.pack(fill="x", pady=(0, 10))

        # 最高分
        self._click_best = 0
        self._click_best_var = tk.StringVar(value="最高：0 次")
        tk.Label(f, textvariable=self._click_best_var,
                 bg=self.C_BG, fg=self.C_GOLD,
                 font=("Microsoft YaHei", 9, "bold")).pack()

        # 开始按钮
        self._click_start_btn = tk.Button(
            f, text="🚀 开始！",
            bg=self.C_GREEN, fg="#FDFAF2",
            font=("Microsoft YaHei", 10, "bold"),
            relief="flat", bd=0, padx=20, pady=8,
            activebackground="#5a7460", cursor="hand2",
            command=self._click_start,
        )
        self._click_start_btn.pack(pady=(8, 0))

    def _click_start(self):
        if self._click_running:
            return
        self._click_running = True
        self._click_score   = 0
        self._click_remain  = self._click_time
        self._click_score_var.set("0")
        self._click_time_var.set(str(self._click_time))
        self._click_target_btn.config(state="normal", bg=self.C_ACCENT)
        self._click_start_btn.config(state="disabled", bg=self.C_MUTED)
        self._click_hint.config(text="快点！快点！ ⚡", fg=self.C_FG)
        self.pet.show_bubble("加油加油！快点我！⚡", timeout_ms=3000)
        self.pet.play_anim("happy", once=True)
        self._click_countdown()

    def _click_countdown(self):
        if self._click_remain <= 0:
            self._click_end()
            return
        self._click_time_var.set(str(self._click_remain))
        if self._click_remain <= 5:
            self._click_target_btn.config(bg=self.C_RED)
        self._click_remain -= 1
        self._click_after = self.pet.root.after(1000, self._click_countdown)

    def _on_click_target(self):
        if not self._click_running:
            return
        self._click_score += 1
        self._click_score_var.set(str(self._click_score))
        # 随机抖动效果（改变按钮颜色闪一下）
        colors = ["#e056a8", "#6E8B74", "#9b59b6", "#5a7460", "#6E8B74"]
        import random
        self._click_target_btn.config(bg=random.choice(colors))

    def _click_end(self):
        self._click_running = False
        if self._click_after:
            self.pet.root.after_cancel(self._click_after)
        self._click_target_btn.config(state="disabled", bg=self.C_MUTED)
        self._click_start_btn.config(state="normal", bg=self.C_GREEN)
        self._click_time_var.set("0")
        score = self._click_score
        # 更新最高分
        if score > self._click_best:
            self._click_best = score
            self._click_best_var.set(f"最高：{score} 次 🏆")
            self._click_hint.config(
                text=f"🏆 新纪录！{score} 次！太厉害了！",
                fg=self.C_GOLD)
            self.pet.show_bubble(f"哇！{score}次！新纪录！！💪✨", timeout_ms=5000)
            self.pet.play_anim("happy", once=True)
        else:
            level = "不错哦！" if score >= 50 else "继续加油！"
            self._click_hint.config(
                text=f"本次 {score} 次，{level}",
                fg=self.C_FG)
            self.pet.show_bubble(f"这次{score}次～{level} 💜", timeout_ms=4000)
            self.pet.play_anim("talk", once=True)

    # ══════════════════════════════════════════════════════════════════
    # 记忆翻牌
    # ══════════════════════════════════════════════════════════════════
    # 每关的牌面配置：(列数, 行数)  → 总牌数必须为偶数
    MEMORY_LEVELS = [
        (2, 2),   # 关卡1：4张
        (4, 2),   # 关卡2：8张
        (4, 3),   # 关卡3：12张
        (4, 4),   # 关卡4：16张
        (5, 4),   # 关卡5：20张
        (6, 4),   # 关卡6：24张
    ]

    # 卡面 emoji 池（至少12对，取前 n 对即可）
    MEMORY_EMOJIS = [
        "🍓","🍋","🍇","🍉","🌸","🦋","🐱","🐸",
        "🍀","⭐","🌈","🎈","🐼","🦄","🍩","🎵",
        "🌙","🍦","🐰","🦊","🎀","🍭","🌺","🎠",
    ]

    def _build_memory_tab(self, nb):
        f = tk.Frame(nb, bg=self.C_BG)
        nb.add(f, text="  🃏 记忆翻牌  ")

        # ── 顶部信息栏 ───────────────────────────────────────────────
        info = tk.Frame(f, bg=self.C_HDR, padx=12, pady=6)
        info.pack(fill="x")

        # 关卡
        tk.Label(info, text="关卡", bg=self.C_HDR, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 8)).grid(row=0, column=0, padx=(0,2))
        self._mem_level_var = tk.StringVar(value="1")
        tk.Label(info, textvariable=self._mem_level_var,
                 bg=self.C_HDR, fg=self.C_FG,
                 font=("Microsoft YaHei", 13, "bold"), width=2).grid(row=0, column=1, padx=(0,14))

        # 翻牌次数
        tk.Label(info, text="翻牌", bg=self.C_HDR, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 8)).grid(row=0, column=2, padx=(0,2))
        self._mem_flips_var = tk.StringVar(value="0")
        tk.Label(info, textvariable=self._mem_flips_var,
                 bg=self.C_HDR, fg=self.C_RED,
                 font=("Microsoft YaHei", 13, "bold"), width=3).grid(row=0, column=3, padx=(0,14))

        # 已配对
        tk.Label(info, text="配对", bg=self.C_HDR, fg=self.C_MUTED,
                 font=("Microsoft YaHei", 8)).grid(row=0, column=4, padx=(0,2))
        self._mem_pairs_var = tk.StringVar(value="0/0")
        tk.Label(info, textvariable=self._mem_pairs_var,
                 bg=self.C_HDR, fg=self.C_GREEN,
                 font=("Microsoft YaHei", 13, "bold"), width=5).grid(row=0, column=5, padx=(0,14))

        # 计时
        tk.Label(info, text="⏱", bg=self.C_HDR, fg=self.C_MUTED,
                 font=("", 9)).grid(row=0, column=6, padx=(0,2))
        self._mem_time_var = tk.StringVar(value="0s")
        tk.Label(info, textvariable=self._mem_time_var,
                 bg=self.C_HDR, fg=self.C_FG,
                 font=("Microsoft YaHei", 11, "bold"), width=5).grid(row=0, column=7)

        # ── 牌面区域（可滚动） ────────────────────────────────────────
        mem_scroll_outer = tk.Frame(f, bg=self.C_BG)
        mem_scroll_outer.pack(fill="both", expand=True, padx=8, pady=6)
        _mem_vsb = tk.Scrollbar(mem_scroll_outer, orient="vertical")
        _mem_vsb.pack(side="right", fill="y")
        _mem_hsb = tk.Scrollbar(mem_scroll_outer, orient="horizontal")
        _mem_hsb.pack(side="bottom", fill="x")
        self._mem_canvas = tk.Canvas(mem_scroll_outer, bg=self.C_BG,
                                     yscrollcommand=_mem_vsb.set,
                                     xscrollcommand=_mem_hsb.set,
                                     highlightthickness=0)
        self._mem_canvas.pack(side="left", fill="both", expand=True)
        _mem_vsb.config(command=self._mem_canvas.yview)
        _mem_hsb.config(command=self._mem_canvas.xview)
        self._mem_board_frame = tk.Frame(self._mem_canvas, bg=self.C_BG)
        self._mem_board_win = self._mem_canvas.create_window(
            (0, 0), window=self._mem_board_frame, anchor="nw")

        def _mem_board_configure(e):
            self._mem_canvas.configure(
                scrollregion=self._mem_canvas.bbox("all"))
        self._mem_board_frame.bind("<Configure>", _mem_board_configure)

        def _mem_wheel(e):
            self._mem_canvas.yview_scroll(
                int(-1*(e.delta/120)) if e.delta else (-1 if e.num==4 else 1),
                "units")
        self._mem_canvas.bind("<MouseWheel>", _mem_wheel)
        self._mem_canvas.bind("<Button-4>", _mem_wheel)
        self._mem_canvas.bind("<Button-5>", _mem_wheel)

        # ── 艾薇尔提示语 ─────────────────────────────────────────────
        self._mem_hint = tk.Label(
            f, text="点击「开始」，艾薇尔陪你翻牌吧！",
            bg="#EEF3E8", fg=self.C_FG,
            font=("Microsoft YaHei", 9),
            wraplength=300, justify="center",
            padx=10, pady=6,
        )
        self._mem_hint.pack(fill="x", padx=8, pady=(0, 4))

        # ── 底部按钮 ─────────────────────────────────────────────────
        btn_row = tk.Frame(f, bg=self.C_BG)
        btn_row.pack(pady=(0, 8))

        self._mem_start_btn = tk.Button(
            btn_row, text="🎲 开始游戏",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 9, "bold"),
            relief="flat", bd=0, padx=14, pady=7,
            activebackground=self.C_ACCENT_D, cursor="hand2",
            command=lambda: self._mem_start(1),
        )
        self._mem_start_btn.pack(side="left", padx=(0, 8))

        self._mem_next_btn = tk.Button(
            btn_row, text="下一关 ▶",
            bg=self.C_GREEN, fg="#FDFAF2",
            font=("Microsoft YaHei", 9, "bold"),
            relief="flat", bd=0, padx=14, pady=7,
            activebackground="#5a7460", cursor="hand2",
            state="disabled",
            command=self._mem_next_level,
        )
        self._mem_next_btn.pack(side="left")

        # 内部状态
        self._mem_cards      = []     # list of dict: {btn, emoji, flipped, matched}
        self._mem_selected   = []     # 当前翻开的 1~2 张索引
        self._mem_locked     = False  # 正在展示不匹配时锁定输入
        self._mem_flips      = 0
        self._mem_pairs_done = 0
        self._mem_pairs_total= 0
        self._mem_level      = 1
        self._mem_elapsed    = 0
        self._mem_timer_id   = None
        self._mem_running    = False

    # ── 开始某关 ──────────────────────────────────────────────────────
    def _mem_start(self, level: int):
        import random

        # 停旧计时器
        if self._mem_timer_id:
            self.pet.root.after_cancel(self._mem_timer_id)
            self._mem_timer_id = None

        self._mem_level      = level
        self._mem_flips      = 0
        self._mem_pairs_done = 0
        self._mem_elapsed    = 0
        self._mem_running    = True
        self._mem_selected   = []
        self._mem_locked     = False

        cols, rows = self.MEMORY_LEVELS[min(level - 1, len(self.MEMORY_LEVELS) - 1)]
        total = cols * rows
        n_pairs = total // 2

        self._mem_pairs_total = n_pairs
        self._mem_level_var.set(str(level))
        self._mem_flips_var.set("0")
        self._mem_pairs_var.set(f"0/{n_pairs}")
        self._mem_time_var.set("0s")
        self._mem_next_btn.config(state="disabled")
        self._mem_start_btn.config(text="🔄 重新开始",
                                   command=lambda: self._mem_start(self._mem_level))

        # 生成牌
        emojis = (self.MEMORY_EMOJIS[:n_pairs] * 2)
        random.shuffle(emojis)

        # 清空牌面
        for w in self._mem_board_frame.winfo_children():
            w.destroy()
        self._mem_cards = []

        # 动态计算按钮尺寸
        btn_w = max(3, 22 // cols)
        btn_h = max(1, 10 // rows)
        font_size = max(10, 24 - cols * 2)

        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                emoji = emojis[idx]

                btn = tk.Button(
                    self._mem_board_frame,
                    text="？",
                    width=btn_w, height=btn_h,
                    bg=self.C_HDR, fg=self.C_MUTED,
                    font=("Microsoft YaHei", font_size),
                    relief="flat", bd=1,
                    activebackground=self.C_BORDER,
                    cursor="hand2",
                )
                btn.grid(row=r, column=c, padx=2, pady=2, sticky="nsew")
                self._mem_board_frame.columnconfigure(c, weight=1)
                self._mem_board_frame.rowconfigure(r, weight=1)

                card = {"btn": btn, "emoji": emoji, "flipped": False, "matched": False}
                self._mem_cards.append(card)
                btn.config(command=lambda i=idx: self._mem_flip(i))

        # 开始前短暂展示所有牌（偷看机会）
        peek_ms = max(2000, 3000 - level * 200)   # 关卡越高，偷看时间越短
        self._mem_hint.config(
            text=f"记住它们！{peek_ms//1000}.{(peek_ms%1000)//100}秒后翻面～ 👀",
            fg=self.C_GOLD)
        self.pet.show_bubble(f"快看！记住位置哦！👀", timeout_ms=peek_ms)
        self.pet.play_anim("talk", once=True)

        for card in self._mem_cards:
            card["btn"].config(text=card["emoji"], bg="#EEF3E8", fg=self.C_FG)
        self._mem_locked = True

        def hide_all():
            for card in self._mem_cards:
                if not card["matched"]:
                    card["btn"].config(text="？", bg=self.C_HDR, fg=self.C_MUTED)
            self._mem_locked = False
            self._mem_hint.config(text="开始翻牌吧！找出所有配对～ 🃏", fg=self.C_FG)
            self._mem_tick()   # 启动计时

        self.pet.root.after(peek_ms, hide_all)

    # ── 计时器 ────────────────────────────────────────────────────────
    def _mem_tick(self):
        if not self._mem_running:
            return
        self._mem_elapsed += 1
        self._mem_time_var.set(f"{self._mem_elapsed}s")
        self._mem_timer_id = self.pet.root.after(1000, self._mem_tick)

    # ── 翻牌逻辑 ──────────────────────────────────────────────────────
    def _mem_flip(self, idx: int):
        if self._mem_locked:
            return
        card = self._mem_cards[idx]
        if card["flipped"] or card["matched"]:
            return

        # 翻开
        card["flipped"] = True
        card["btn"].config(text=card["emoji"], bg="#EEF3E8", fg=self.C_FG,
                           activebackground="#d8ead8")
        self._mem_selected.append(idx)

        if len(self._mem_selected) == 1:
            return   # 等第二张

        # 两张都翻开了
        self._mem_flips += 1
        self._mem_flips_var.set(str(self._mem_flips))

        i1, i2 = self._mem_selected
        c1, c2 = self._mem_cards[i1], self._mem_cards[i2]

        if c1["emoji"] == c2["emoji"]:
            # 配对成功
            c1["matched"] = c2["matched"] = True
            c1["btn"].config(bg="#b8ddb8", activebackground="#b8ddb8")
            c2["btn"].config(bg="#b8ddb8", activebackground="#b8ddb8")
            self._mem_selected = []
            self._mem_pairs_done += 1
            self._mem_pairs_var.set(f"{self._mem_pairs_done}/{self._mem_pairs_total}")

            # 随机鼓励
            import random
            cheers = ["配对成功！✨", "太棒了！继续～ 🎉", "记忆力超好！💜", "就是它！✅"]
            self._mem_hint.config(text=random.choice(cheers), fg=self.C_GREEN)

            if self._mem_pairs_done == self._mem_pairs_total:
                self._mem_complete()
        else:
            # 不匹配，短暂显示后翻回
            self._mem_locked = True
            import random
            teases = ["哎呀不是这两个～ 😅", "再想想！加油💪", "不对哦，记清楚～ 👀", "差一点！再试试～"]
            self._mem_hint.config(text=random.choice(teases), fg=self.C_RED)

            def flip_back():
                c1["flipped"] = c2["flipped"] = False
                c1["btn"].config(text="？", bg=self.C_HDR, fg=self.C_MUTED,
                                 activebackground=self.C_BORDER)
                c2["btn"].config(text="？", bg=self.C_HDR, fg=self.C_MUTED,
                                 activebackground=self.C_BORDER)
                self._mem_selected = []
                self._mem_locked = False

            self.pet.root.after(900, flip_back)

    # ── 过关 ──────────────────────────────────────────────────────────
    def _mem_complete(self):
        self._mem_running = False
        if self._mem_timer_id:
            self.pet.root.after_cancel(self._mem_timer_id)

        t = self._mem_elapsed
        f = self._mem_flips
        level = self._mem_level
        is_last = (level >= len(self.MEMORY_LEVELS))

        if is_last:
            self._mem_hint.config(
                text=f"🏆 全部通关！用时{t}秒，翻了{f}次\n太厉害了！！",
                fg=self.C_GOLD)
            self._mem_next_btn.config(state="disabled")
            self.pet.show_bubble("全通关了！！太厉害了！🏆💜", timeout_ms=6000)
            self.pet.play_anim("happy", once=True)
        else:
            self.pet.show_bubble(f"通关！{t}秒{f}次翻牌，好厉害！💜", timeout_ms=4000)
            self.pet.play_anim("happy", once=True)
            self._mem_next_btn.config(state="normal")
            self._mem_countdown_to_next(3, level)

    def _mem_countdown_to_next(self, remain: int, level: int):
        """倒计时 remain 秒后自动进入下一关"""
        if remain > 0:
            self._mem_hint.config(
                text=f"🎉 第{level}关通关！{remain} 秒后自动进入下一关…",
                fg=self.C_GOLD)
            self.pet.root.after(
                1000, lambda: self._mem_countdown_to_next(remain - 1, level))
        else:
            self._mem_hint.config(text="", fg=self.C_FG)
            self._mem_next_level()

    def _mem_next_level(self):
        self._mem_next_btn.config(state="disabled")
        self._mem_start(self._mem_level + 1)

    # ── 窗口控制 ──────────────────────────────────────────────────────
    def show(self):
        px = self.pet.root.winfo_x() + self.pet.win_w + 8
        py = self.pet.root.winfo_y()
        self.win.geometry(f"380x520+{px}+{py}")
        self.win.deiconify()
        self.win.lift()

    def hide(self):
        self.win.withdraw()


# ══════════════════════════════════════════════════════════════════════
# 占卜抽签面板
# ══════════════════════════════════════════════════════════════════════
class FortunePanel:
    """艾薇尔的随机占卜 / 抽签小游戏"""

    C_BG      = "#F2E6CE"
    C_HDR     = "#E0D8B8"
    C_ACCENT  = "#6E8B74"
    C_FG      = "#2d4a32"
    C_MUTED   = "#7a9070"
    C_BORDER  = "#C8C0A0"

    # ── 签文库 ────────────────────────────────────────────────────────
    FORTUNES = [
        ("大吉", "⭐⭐⭐⭐⭐", "#7a3a20",
         "万事顺遂，心想事成！\n今天是你大放光彩的日子，\n勇敢迈出那一步吧～ 🌟"),
        ("中吉", "⭐⭐⭐⭐", "#c8860a",
         "诸事顺利，小有收获。\n保持好心情，好事会悄悄来敲门的！ 🍀"),
        ("小吉", "⭐⭐⭐", "#6E8B74",
         "平稳安好，细水长流。\n不必着急，慢慢积累，\n未来可期哦～ 🌱"),
        ("末吉", "⭐⭐", "#4a7a60",
         "略有起伏，需要耐心。\n多喝热水，休息好，\n一切都会过去的！ ☕"),
        ("凶", "⭐", "#5a7460",
         "今天宜低调行事，\n遇到困难不要气馁，\n艾薇尔永远支持你！ 💜"),
    ]

    # ── 每日心情 ──────────────────────────────────────────────────────
    MOODS = [
        ("今日宜", [
            "睡个好觉 💤", "吃点甜食 🍰", "听音乐放松 🎵",
            "和朋友聊聊 💬", "散散步 🌸", "看喜欢的书 📖",
            "整理桌面 ✨", "喝杯蓝莓果汁 🫐",
        ]),
        ("今日忌", [
            "熬夜 🌙", "乱花钱 💸", "忘记喝水 💧",
            "发脾气 😤", "刷手机超过两小时 📱",
            "跳过正餐 🍱", "胡思乱想 🌀",
        ]),
    ]

    # ── 幸运元素 ─────────────────────────────────────────────────────
    LUCKY = {
        "颜色": ["薰衣草紫 💜", "蜜桃粉 🍑", "天空蓝 💙",
                 "抹茶绿 🍵", "奶油白 🤍", "樱花粉 🌸"],
        "数字": ["3", "7", "11", "18", "24", "42"],
        "方位": ["东南 ☀️", "正北 🌙", "西南 🌿", "正东 🌅"],
    }

    def __init__(self, pet: "PetWindow"):
        import random
        self._random = random
        self.pet = pet

        self.win = tk.Toplevel(pet.root)
        self.win.overrideredirect(True)
        self.win.wm_attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.configure(bg=self.C_BG)
        self.win.after(50, lambda: _apply_round_corners(self.win))
        self.win.resizable(True, True)

        # ── 标题栏 ─────────────────────────────────────────────────────
        header = tk.Frame(self.win, bg=self.C_HDR, height=46)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="🔮  艾薇尔的今日占卜",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 11, "bold"),
        ).pack(side="left", padx=14, pady=10)
        tk.Button(
            header, text="✕", bg=self.C_HDR, fg=self.C_ACCENT,
            bd=0, relief="flat", font=("", 11),
            activebackground=self.C_BORDER, cursor="hand2",
            command=self.hide,
        ).pack(side="right", padx=10)
        tk.Frame(self.win, bg=self.C_BORDER, height=1).pack(fill="x")

        # 拖拽支持
        self._drag_ox = 0; self._drag_oy = 0
        def _on_hdr_press(e, w=self.win):
            self._drag_ox = e.x_root - w.winfo_x()
            self._drag_oy = e.y_root - w.winfo_y()
        def _on_hdr_drag(e, w=self.win):
            w.geometry(f"+{e.x_root - self._drag_ox}+{e.y_root - self._drag_oy}")
        for _dw in [header] + header.winfo_children():
            _dw.bind("<ButtonPress-1>", _on_hdr_press)
            _dw.bind("<B1-Motion>",     _on_hdr_drag)


        # ── 可滚动 body ────────────────────────────────────────────────
        scroll_outer = tk.Frame(self.win, bg=self.C_BG)
        scroll_outer.pack(fill="both", expand=True)
        _vsb = tk.Scrollbar(scroll_outer, orient="vertical")
        _vsb.pack(side="right", fill="y")
        _canvas = tk.Canvas(scroll_outer, bg=self.C_BG,
                            yscrollcommand=_vsb.set, highlightthickness=0)
        _canvas.pack(side="left", fill="both", expand=True)
        _vsb.config(command=_canvas.yview)
        body = tk.Frame(_canvas, bg=self.C_BG, padx=20, pady=16)
        _body_id = _canvas.create_window((0, 0), window=body, anchor="nw")

        def _on_body_configure(e):
            _canvas.configure(scrollregion=_canvas.bbox("all"))
        def _on_canvas_configure(e):
            _canvas.itemconfig(_body_id, width=e.width)
        body.bind("<Configure>", _on_body_configure)
        _canvas.bind("<Configure>", _on_canvas_configure)
        # 鼠标滚轮绑定
        def _on_wheel(e):
            _canvas.yview_scroll(int(-1*(e.delta/120)) if e.delta else
                                 (-1 if e.num==4 else 1), "units")
        for w in (scroll_outer, _canvas, body):
            w.bind("<MouseWheel>", _on_wheel)
            w.bind("<Button-4>", _on_wheel)
            w.bind("<Button-5>", _on_wheel)

        # ── 签筒区域 ──────────────────────────────────────────────────
        stick_frame = tk.Frame(body, bg=self.C_BG)
        stick_frame.pack(pady=(0, 10))

        # 签筒图案（纯文字装饰）
        self._barrel_lbl = tk.Label(
            stick_frame,
            text="🎋\n签  筒",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 22),
            width=6, height=3,
            relief="flat",
        )
        self._barrel_lbl.pack()

        # 摇签按钮
        self._shake_btn = tk.Button(
            body, text="🎴  摇一摇，求签！",
            bg=self.C_ACCENT, fg="#FDFAF2",
            font=("Microsoft YaHei", 11, "bold"),
            relief="flat", bd=0, padx=20, pady=10,
            activebackground="#5a7460", cursor="hand2",
            command=self._draw_fortune,
        )
        self._shake_btn.pack(pady=(0, 14))

        tk.Frame(body, bg=self.C_BORDER, height=1).pack(fill="x", pady=(0, 12))

        # ── 签文结果区 ────────────────────────────────────────────────
        self._result_frame = tk.Frame(body, bg=self.C_BG)
        self._result_frame.pack(fill="x")

        # 签名（大吉 / 中吉 ...）
        self._fortune_name = tk.Label(
            self._result_frame, text="",
            bg=self.C_BG, fg=self.C_FG,
            font=("Microsoft YaHei", 26, "bold"),
        )
        self._fortune_name.pack()

        # 星级
        self._fortune_stars = tk.Label(
            self._result_frame, text="",
            bg=self.C_BG, fg="#b8860b",
            font=("", 13),
        )
        self._fortune_stars.pack(pady=(2, 6))

        # 签文
        self._fortune_text = tk.Label(
            self._result_frame, text="",
            bg="#EEF3E8", fg=self.C_FG,
            font=("Microsoft YaHei", 10),
            wraplength=260, justify="center",
            padx=14, pady=10, relief="flat",
        )
        self._fortune_text.pack(fill="x", pady=(0, 10))

        # ── 今日宜 / 忌 ───────────────────────────────────────────────
        yiji_frame = tk.Frame(body, bg=self.C_BG)
        yiji_frame.pack(fill="x", pady=(0, 8))

        self._yi_lbl = tk.Label(
            yiji_frame, text="", bg="#dceede", fg="#2d5e32",
            font=("Microsoft YaHei", 9),
            padx=10, pady=6, wraplength=120, justify="center",
        )
        self._yi_lbl.pack(side="left", expand=True, fill="x", padx=(0, 6))

        self._ji_lbl = tk.Label(
            yiji_frame, text="", bg="#f0e5d4", fg="#7a3a20",
            font=("Microsoft YaHei", 9),
            padx=10, pady=6, wraplength=120, justify="center",
        )
        self._ji_lbl.pack(side="left", expand=True, fill="x")

        # ── 幸运元素 ──────────────────────────────────────────────────
        self._lucky_lbl = tk.Label(
            body, text="",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 9),
            padx=12, pady=6, justify="center",
        )
        self._lucky_lbl.pack(fill="x", pady=(0, 4))

        # ── 再抽一次 小字提示 ─────────────────────────────────────────
        self._hint_lbl = tk.Label(
            body, text="",
            bg=self.C_BG, fg=self.C_MUTED,
            font=("Microsoft YaHei", 8),
        )
        self._hint_lbl.pack(pady=(4, 0))

        self.win.withdraw()

    # ── 抽签逻辑 ──────────────────────────────────────────────────────
    def _draw_fortune(self):
        import random as _r

        # 签文
        name, stars, color, text = _r.choice(self.FORTUNES)
        self._fortune_name.config(text=name, fg=color)
        self._fortune_stars.config(text=stars)
        self._fortune_text.config(text=text)

        # 今日宜 / 忌
        yi_item = _r.choice(self.MOODS[0][1])
        ji_item = _r.choice(self.MOODS[1][1])
        self._yi_lbl.config(text=f"今日宜\n{yi_item}")
        self._ji_lbl.config(text=f"今日忌\n{ji_item}")

        # 幸运元素
        lucky_color  = _r.choice(self.LUCKY["颜色"])
        lucky_number = _r.choice(self.LUCKY["数字"])
        lucky_dir    = _r.choice(self.LUCKY["方位"])
        self._lucky_lbl.config(
            text=f"🎨 幸运色：{lucky_color}    🔢 幸运数：{lucky_number}    🧭 幸运方位：{lucky_dir}"
        )

        self._hint_lbl.config(text="✨ 点击「摇一摇」可以再抽一次哦～")

        # 签筒动画（变换一下 emoji）
        self._barrel_lbl.config(text="✨\n开  签")
        self.win.after(800, lambda: self._barrel_lbl.config(text="🎋\n签  筒"))

        # 艾薇尔说话 + 播动画
        bubble_map = {"大吉": f"恭喜你抽到{name}！{text.splitlines()[0]}",
                      "中吉": f"抽到{name}啦～ {text.splitlines()[0]}",
                      "小吉": f"{name}哦～ {text.splitlines()[0]}",
                      "末吉": f"是{name}呢…{text.splitlines()[0]}",
                      "凶":   f"别担心，{name}只是今天～ 艾薇尔陪着你！💜"}
        self.pet.show_bubble(bubble_map.get(name, text.splitlines()[0]), timeout_ms=5000)
        self.pet._touch_active()
        self.pet.play_anim("talk", once=True)

    def show(self):
        px = self.pet.root.winfo_x() + self.pet.win_w + 8
        py = self.pet.root.winfo_y()
        self.win.geometry(f"340x560+{px}+{py}")
        self.win.deiconify()
        self.win.lift()

    def hide(self):
        self.win.withdraw()


# ══════════════════════════════════════════════════════════════════════
# 外观设置面板
# ══════════════════════════════════════════════════════════════════════
class ScalePanel:
    SCALE_MIN = 0.05
    SCALE_MAX = 0.40
    FPS_MIN   = 1
    FPS_MAX   = 60

    C_BG     = "#F2E6CE"
    C_HDR    = "#E0D8B8"
    C_ACCENT = "#6E8B74"
    C_FG     = "#2d4a32"
    C_MUTED  = "#7a9070"
    C_BORDER = "#C8C0A0"

    def __init__(self, pet: "PetWindow"):
        self.pet = pet
        self.win = tk.Toplevel(pet.root)
        self.win.overrideredirect(True)
        self.win.wm_attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.configure(bg=self.C_BG)
        self.win.after(50, lambda: _apply_round_corners(self.win))

        # ── 标题栏 ─────────────────────────────────────────────────────
        header = tk.Frame(self.win, bg=self.C_HDR, height=42)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="✨  外观设置",
            bg=self.C_HDR, fg=self.C_FG,
            font=("Microsoft YaHei", 11, "bold"),
        ).pack(side="left", padx=14, pady=8)
        tk.Button(
            header, text="✕", bg=self.C_HDR, fg=self.C_ACCENT,
            bd=0, relief="flat", font=("", 11),
            activebackground=self.C_BORDER, cursor="hand2",
            command=self.hide,
        ).pack(side="right", padx=10)
        tk.Frame(self.win, bg=self.C_BORDER, height=1).pack(fill="x")

        # 拖拽支持
        self._drag_ox = 0; self._drag_oy = 0
        def _on_hdr_press(e, w=self.win):
            self._drag_ox = e.x_root - w.winfo_x()
            self._drag_oy = e.y_root - w.winfo_y()
        def _on_hdr_drag(e, w=self.win):
            w.geometry(f"+{e.x_root - self._drag_ox}+{e.y_root - self._drag_oy}")
        for _dw in [header] + header.winfo_children():
            _dw.bind("<ButtonPress-1>", _on_hdr_press)
            _dw.bind("<B1-Motion>",     _on_hdr_drag)


        frame = tk.Frame(self.win, bg=self.C_BG, padx=20, pady=18)
        frame.pack(fill="both", expand=True)

        def section_label(text, row):
            tk.Label(
                frame, text=text,
                font=("Microsoft YaHei", 10, "bold"),
                fg=self.C_FG, bg=self.C_BG,
            ).grid(row=row, column=0, columnspan=3, pady=(0, 8), sticky="w")

        def minus_btn(cmd, row, col):
            tk.Button(
                frame, text="－", width=3,
                bg=self.C_HDR, fg=self.C_FG,
                relief="flat", bd=0, padx=6, pady=4,
                activebackground=self.C_BORDER, cursor="hand2",
                command=cmd,
            ).grid(row=row, column=col, padx=(0, 4))

        def plus_btn(cmd, row, col):
            tk.Button(
                frame, text="＋", width=3,
                bg=self.C_HDR, fg=self.C_FG,
                relief="flat", bd=0, padx=6, pady=4,
                activebackground=self.C_BORDER, cursor="hand2",
                command=cmd,
            ).grid(row=row, column=col, padx=(4, 0))

        def reset_btn(text, cmd, row):
            tk.Button(
                frame, text=text,
                bg=self.C_ACCENT, fg="#FDFAF2",
                font=("Microsoft YaHei", 9),
                relief="flat", bd=0, padx=14, pady=5,
                activebackground="#5a7460", cursor="hand2",
                command=cmd,
            ).grid(row=row, column=0, columnspan=3, pady=(8, 0))

        # ── 大小 ──────────────────────────────────────────────────────
        section_label("🐾  桌宠大小", 0)
        minus_btn(self._size_down, 1, 0)
        self._size_var = tk.IntVar(value=round(pet.scale * 100))
        ttk.Scale(
            frame,
            from_=round(self.SCALE_MIN * 100),
            to=round(self.SCALE_MAX * 100),
            orient="horizontal", length=200,
            variable=self._size_var,
            command=self._on_size_slide,
        ).grid(row=1, column=1, padx=4)
        plus_btn(self._size_up, 1, 2)

        self._size_label = tk.Label(
            frame, text=self._size_text(), width=8,
            fg=self.C_ACCENT, font=("Microsoft YaHei", 10, "bold"),
            bg=self.C_BG,
        )
        self._size_label.grid(row=2, column=0, columnspan=3, pady=(6, 0))
        reset_btn(f"重置大小 (15%)", self._reset_size, 3)

        # 分隔线
        tk.Frame(frame, bg=self.C_BORDER, height=1).grid(
            row=4, column=0, columnspan=3, sticky="ew", pady=16)

        # ── 速度 ──────────────────────────────────────────────────────
        section_label("⚡  播放速度", 5)
        minus_btn(self._fps_down, 6, 0)
        self._fps_var = tk.IntVar(value=pet.fps)
        ttk.Scale(
            frame,
            from_=self.FPS_MIN, to=self.FPS_MAX,
            orient="horizontal", length=200,
            variable=self._fps_var,
            command=self._on_fps_slide,
        ).grid(row=6, column=1, padx=4)
        plus_btn(self._fps_up, 6, 2)

        self._fps_label = tk.Label(
            frame, text=self._fps_text(), width=8,
            fg=self.C_ACCENT, font=("Microsoft YaHei", 10, "bold"),
            bg=self.C_BG,
        )
        self._fps_label.grid(row=7, column=0, columnspan=3, pady=(6, 0))
        reset_btn(f"重置速度 ({FPS} fps)", self._reset_fps, 8)

        self.win.withdraw()

    def _size_text(self): return f"{self._size_var.get()}%"
    def _fps_text(self):  return f"{self._fps_var.get()} fps"

    def _apply_size(self):
        self._size_label.config(text=self._size_text())
        self.pet.set_scale(self._size_var.get() / 100.0)
    def _on_size_slide(self, _=None): self._apply_size()
    def _size_down(self):
        v = max(round(self.SCALE_MIN*100), self._size_var.get()-1)
        self._size_var.set(v); self._apply_size()
    def _size_up(self):
        v = min(round(self.SCALE_MAX*100), self._size_var.get()+1)
        self._size_var.set(v); self._apply_size()
    def _reset_size(self):
        self._size_var.set(round(SCALE*100)); self._apply_size()

    def _apply_fps(self):
        self._fps_label.config(text=self._fps_text())
        self.pet.set_fps(self._fps_var.get())
    def _on_fps_slide(self, _=None): self._apply_fps()
    def _fps_down(self):
        v = max(self.FPS_MIN, self._fps_var.get()-1)
        self._fps_var.set(v); self._apply_fps()
    def _fps_up(self):
        v = min(self.FPS_MAX, self._fps_var.get()+1)
        self._fps_var.set(v); self._apply_fps()
    def _reset_fps(self):
        self._fps_var.set(FPS); self._apply_fps()

    def sync_slider(self, scale: float):
        self._size_var.set(round(scale * 100))
        self._size_label.config(text=self._size_text())
    def sync_fps(self, fps: int):
        self._fps_var.set(fps)
        self._fps_label.config(text=self._fps_text())

    def show(self):
        px = self.pet.root.winfo_x() + self.pet.win_w + 8
        py = self.pet.root.winfo_y() + 40
        self.win.geometry(f"+{px}+{py}")
        self.win.deiconify()
        self.win.lift()
    def hide(self):
        self.win.withdraw()


# ══════════════════════════════════════════════════════════════════════
# 主窗口
# ══════════════════════════════════════════════════════════════════════
class PetWindow:
    FOOT_RATIO = 550 / 600

    def __init__(self):
        self.scale = SCALE
        self.fps   = FPS
        self.win_w = WINDOW_W
        self.win_h = WINDOW_H

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.wm_attributes("-topmost", True)
        self.root.wm_attributes("-transparentcolor", "#000000")
        self.root.configure(bg="#000000")
        self.root.geometry(f"{self.win_w}x{self.win_h}+50+50")

        self.canvas = tk.Canvas(
            self.root, width=self.win_w, height=self.win_h,
            bg="#000000", highlightthickness=0
        )
        self.canvas.pack()

        self._drag_x = 0
        self._drag_y = 0
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>",     self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)   # ← 贴边吸附
        self.canvas.bind("<ButtonPress-3>",   self._on_right_click)
        self.canvas.bind("<MouseWheel>",      self._on_wheel)
        self.canvas.bind("<Button-4>",        self._on_wheel)
        self.canvas.bind("<Button-5>",        self._on_wheel)
        self.canvas.bind("<Motion>",          self._on_mouse_move)

        # caress 检测
        self._caress_x_history = []   # 最近鼠标 x 坐标
        self._caress_active    = False

        self.armature  = None
        self.clip      = None
        self.regions   = {}
        self._baked        = {}   # {clip_name: [PhotoImage, ...]}
        self._baked_mirror = {}   # 水平镜像版
        self._mirror       = False  # True=当前显示镜像（向右走）
        self._baking   = False
        self.frame     = 0
        self._image_id = None
        self._tick_id  = None

        # 动画状态机
        self._anim_state   = "idle"
        self._anim_once    = False   # True=播完一次就回 idle
        self._anim_once_cb = None
        self._anim_freeze  = False   # True=播完最后一帧后停在该帧不循环

        # 闲置计时
        self._last_active  = time.time()   # 最后一次用户交互时间
        self._is_dragging  = False
        self._idle_phase   = 0   # 0=正常 1=walk 2=sleep 3=remind
        self._walk_enabled = True  # 是否允许自动行走

        self._load_assets()
        self._scale_panel   = ScalePanel(self)
        self._pomodoro      = PomodoroPanel(self)
        self._fortune       = FortunePanel(self)
        self._games         = GamesPanel(self)
        self._bubble        = BubbleWindow(self.root)
        self._chat          = ChatWindow(self)
        self._tick()
        self.root.after(1000, self._check_idle)   # 启动闲置检测

    # ── 工具 ──────────────────────────────────────────────────────────
    def _offset_y(self):
        return int(self.win_h * self.FOOT_RATIO)

    def show_bubble(self, text: str, timeout_ms: int = 4000):
        """对外接口：让桌宠说话。
        气泡贴着角色实际身体，而非透明窗口边缘。
        角色宽度 ≈ 800 * scale，水平居中于窗口中心 + OFFSET_X。
        """
        char_w  = int(800 * self.scale)
        # 角色在屏幕上的左边缘 X
        anchor_x = self.root.winfo_x() + self.win_w // 2 + OFFSET_X
        char_left  = anchor_x - char_w // 2
        char_right = anchor_x + char_w // 2
        # 气泡顶部 Y：角色肩膀附近（窗口顶部偏下一点）
        bubble_y = self.root.winfo_y() + int(self.win_h * 0.15)
        self._bubble.show(
            text,
            char_left, bubble_y,
            char_w, timeout_ms,
        )

    # ── 贴边吸附 ──────────────────────────────────────────────────────
    def _snap_to_edge(self):
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x  = self.root.winfo_x()
        y  = self.root.winfo_y()
        w  = self.win_w
        h  = self.win_h

        # 距各边距离
        dist_left   = x
        dist_right  = sw - (x + w)
        dist_top    = y
        dist_bottom = sh - (y + h)

        # 找最近的边，只要在阈值内就吸附
        min_dist = min(dist_left, dist_right, dist_top, dist_bottom)
        if min_dist > SNAP_THRESHOLD:
            return   # 离边太远，不吸附

        if min_dist == dist_left:
            x = 0
        elif min_dist == dist_right:
            x = sw - w
        elif min_dist == dist_top:
            y = 0
        else:
            y = sh - h

        self.root.geometry(f"+{x}+{y}")

    # ── 资源加载 ──────────────────────────────────────────────────────
    def _load_assets(self):
        ske_path = os.path.join(ASSETS_DIR, "hero_ske.json")
        tex_json = os.path.join(ASSETS_DIR, "hero_tex.json")
        tex_png  = os.path.join(ASSETS_DIR, "hero_tex.png")
        try:
            armatures     = dragonbones.load(ske_path)
            arm_name      = list(armatures.keys())[0]
            self.armature = armatures[arm_name]
            self.regions  = load_atlas(tex_json, tex_png)
            anims         = list(self.armature.animations.keys())
            print(f"[OK] 动画列表: {anims}")
            self.clip = self.armature.animations.get("idle") or                         self.armature.animations[anims[0]]
            self._do_bake_all()
        except Exception as e:
            print(f"[错误] {e}")
            import traceback; traceback.print_exc()

    # ── 烘焙所有动画 ──────────────────────────────────────────────────
    def _do_bake_all(self):
        if not self.armature:
            return
        print(f"[烘焙] scale={self.scale:.3f}  size={self.win_w}×{self.win_h} ...")
        self._baked        = {}
        self._baked_mirror = {}
        for anim_name, clip in self.armature.animations.items():
            frames, frames_mirror = prebake_clip(
                self.armature, clip, self.regions,
                self.win_w, self.win_h,
                self.scale, OFFSET_X, self._offset_y(),
            )
            self._baked[anim_name]        = frames
            self._baked_mirror[anim_name] = frames_mirror
        self.frame = 0
        self._anim_state = "idle"
        self._mirror     = False
        if self._tick_id is None:
            self._tick()

    def _do_bake(self):
        """兼容缩放时重新烘焙"""
        self._do_bake_all()

    def _schedule_bake(self, delay_ms=200):
        if hasattr(self, "_bake_after_id"):
            self.root.after_cancel(self._bake_after_id)
        self._bake_after_id = self.root.after(delay_ms, self._do_bake_all)

    # ── 动画切换 ──────────────────────────────────────────────────────
    def play_anim(self, name: str, once: bool = False, on_done=None, freeze: bool = False):
        """切换到指定动画。once=True 则播完一次后回 idle。freeze=True 则停在最后一帧。"""
        if name not in self._baked:
            print(f"[警告] 动画不存在: {name}")
            return
        if self._anim_state == name and not once and not freeze:
            return
        self._anim_state   = name
        self._anim_once    = once
        self._anim_freeze  = freeze
        self._anim_once_cb = on_done
        self.frame         = 0

    # ── 缩放 / 速度 ───────────────────────────────────────────────────
    def set_scale(self, new_scale: float):
        new_scale = max(ScalePanel.SCALE_MIN, min(ScalePanel.SCALE_MAX, new_scale))
        self.scale = new_scale

        char_h = int(3168 * new_scale)
        char_w = int(800  * new_scale)
        new_h  = char_h + 60
        new_w  = max(char_w + 100, 200)

        old_x = self.root.winfo_x()
        old_y = self.root.winfo_y()
        new_x = old_x + (self.win_w - new_w)
        new_y = old_y + (self.win_h - new_h)

        self.win_w = new_w
        self.win_h = new_h
        self.root.geometry(f"{new_w}x{new_h}+{new_x}+{new_y}")
        self.canvas.config(width=new_w, height=new_h)
        self._scale_panel.sync_slider(new_scale)
        self._schedule_bake()

    def set_fps(self, new_fps: int):
        new_fps = max(ScalePanel.FPS_MIN, min(ScalePanel.FPS_MAX, int(new_fps)))
        self.fps = new_fps
        self._scale_panel.sync_fps(new_fps)

    # ── 滚轮 ──────────────────────────────────────────────────────────
    def _on_wheel(self, event):
        delta = -0.005 if (event.num == 5 or
                           (hasattr(event, "delta") and event.delta < 0)) else +0.005
        self.set_scale(self.scale + delta)
        self._scale_panel.sync_slider(self.scale)

    # ── 动画循环 ──────────────────────────────────────────────────────
    def _tick(self):
        pool   = self._baked_mirror if self._mirror else self._baked
        frames = pool.get(self._anim_state, [])
        if frames:
            idx = int(self.frame)
            # freeze 模式：到最后一帧就钉住，不再推进
            if self._anim_freeze and idx >= len(frames):
                idx = len(frames) - 1
                img = frames[idx]
                self.canvas.itemconfig(self._image_id, image=img)
                self._tick_id = self.root.after(max(1, 1000 // self.fps), self._tick)
                return

            img = frames[idx % len(frames)]
            if self._image_id is None:
                self._image_id = self.canvas.create_image(
                    0, 0, anchor="nw", image=img)
            else:
                self.canvas.itemconfig(self._image_id, image=img)
            self.frame += 1
            # 播完一帧检查是否需要回 idle
            if self.frame >= len(frames):
                if self._anim_freeze:
                    pass   # 由上面的 freeze 分支处理，保持 frame 在末尾
                elif self._anim_once:
                    self._anim_once = False
                    cb = self._anim_once_cb
                    self._anim_once_cb = None
                    self._anim_state = "idle"
                    self.frame = 0
                    if cb:
                        cb()
                else:
                    self.frame = 0
        self._tick_id = self.root.after(max(1, 1000 // self.fps), self._tick)

    # ── 拖拽 ──────────────────────────────────────────────────────────
    def _on_press(self, event):
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()
        self._drag_moved = False
        self._bubble.hide()

    def _on_mouse_move(self, event):
        """检测鼠标在角色上左右晃动，触发 caress 动画"""
        if self._is_dragging or self._anim_state == "drag":
            return

        import time
        now = time.time()
        self._caress_x_history.append((now, event.x))

        # 只保留最近 0.6 秒内的记录
        self._caress_x_history = [
            (t, x) for t, x in self._caress_x_history if now - t < 0.6
        ]

        if len(self._caress_x_history) < 6:
            return

        # 检测方向变化次数（左右来回 >= 2次 = 晃动）
        xs = [x for _, x in self._caress_x_history]
        direction_changes = sum(
            1 for i in range(1, len(xs) - 1)
            if (xs[i] - xs[i-1]) * (xs[i+1] - xs[i]) < 0
        )

        if direction_changes >= 2 and not self._caress_active:
            if "caress" in self._baked:
                self._caress_active = True
                self._caress_x_history.clear()
                def on_caress_done():
                    self._caress_active = False
                    self.play_anim("idle")
                self.play_anim("caress", once=True, on_done=on_caress_done)

    def _on_click(self, event):
        """单击触发 click 动画，播完后打开对话框"""
        if getattr(self, "_drag_moved", False):
            return
        self._touch_active()
        self._caress_active = False           # 重置，防止卡住
        self._caress_x_history.clear()
        def after_click():
            self._caress_x_history.clear()
            self._chat.show()
        self.play_anim("click", once=True, on_done=after_click)

    def _on_drag(self, event):
        self._drag_moved = True
        if not self._is_dragging:
            self._is_dragging = True
            self._touch_active()
            self.play_anim("drag")
        x = event.x_root - self._drag_x
        y = event.y_root - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    def _on_release(self, event):
        if self._is_dragging:
            self._is_dragging = False
            self._touch_active()
            # 拖完回 idle（用 once 平滑过渡）
            self.play_anim("idle")
        self._snap_to_edge()
        if not getattr(self, "_drag_moved", False):
            self._on_click(event)

    # ── 右键菜单 ──────────────────────────────────────────────────────
    def _on_right_click(self, event):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="外观设置…",           command=self._scale_panel.show)
        menu.add_command(label="番茄钟 & 记事本…",    command=self._pomodoro.show)
        menu.add_command(label="💬 和她说话…",         command=self._chat.show)
        menu.add_command(label="🔮 今日占卜…",         command=self._fortune.show)
        menu.add_command(label="🎮 小游戏…",           command=self._games.show)
        menu.add_separator()
        # 行走开关
        walk_label = "🚶 关闭自动行走" if self._walk_enabled else "🚶 开启自动行走"
        menu.add_command(label=walk_label, command=self._toggle_walk)
        menu.add_separator()
        # 手动触发各动画（调试 / 演示用）
        anim_menu = tk.Menu(menu, tearoff=0)
        for anim_name in ["happy", "talk", "wake", "sleep", "remind", "walk"]:
            anim_menu.add_command(
                label=anim_name,
                command=lambda n=anim_name: self._manual_play(n),
            )
        menu.add_cascade(label="播放动画…", menu=anim_menu)
        menu.add_separator()
        menu.add_command(label="退出", command=self.root.destroy)
        menu.post(event.x_root, event.y_root)

    def _toggle_walk(self):
        self._walk_enabled = not self._walk_enabled
        state = "开启" if self._walk_enabled else "关闭"
        self.show_bubble(f"自动行走已{state} {'🚶' if self._walk_enabled else '🛑'}", timeout_ms=2000)

    def _manual_play(self, name: str):
        """右键手动触发动画（one-shot，结束回 idle）"""
        self._touch_active()
        self.play_anim(name, once=True)

    # ── 活跃时间 & 闲置行为 ────────────────────────────────────────────
    def _touch_active(self):
        """任何交互都重置闲置计时，并确保回到清醒状态"""
        now = time.time()
        was_idle = (self._idle_phase > 0)
        self._last_active = now
        self._idle_phase  = 0
        self._anim_freeze = False   # 解除停帧
        # 如果之前在 sleep，播 wake 唤醒
        if was_idle and self._anim_state == "sleep":
            self.play_anim("wake", once=True)

    def _check_idle(self):
        """每秒调用一次，根据闲置时长驱动自动行为"""
        if self._is_dragging:
            self.root.after(1000, self._check_idle)
            return

        elapsed = time.time() - self._last_active

        # 阶段 3：超长闲置 → remind 提醒气泡，之后每5分钟 walk 一次，半小时后 sleep
        if elapsed >= IDLE_REMIND_SEC and self._idle_phase < 3:
            self._idle_phase = 3
            def after_remind():
                self.show_bubble("还在吗？记得休息哦～ 👀", timeout_ms=5000)
                self.play_anim("idle")
                # 每5分钟 walk 一次，共6次（30分钟），最后进入 sleep
                WALK_INTERVAL_MS = 5 * 60 * 1000
                WALK_COUNT       = 6
                def schedule_walk(n=0):
                    # 若用户已交互（_idle_phase 被重置）则取消整个序列
                    if self._idle_phase == 0:
                        return
                    if n >= WALK_COUNT:
                        self.play_anim("sleep", freeze=True)
                        return
                    if self._walk_enabled:
                        self._do_walk()
                    self.root.after(WALK_INTERVAL_MS, lambda: schedule_walk(n + 1))
                self.root.after(WALK_INTERVAL_MS, lambda: schedule_walk(0))
            self.play_anim("remind", once=True, on_done=after_remind)

        # 阶段 2：长时间闲置 → sleep（播完停在最后一帧）
        elif elapsed >= IDLE_SLEEP_SEC and self._idle_phase < 2:
            self._idle_phase = 2
            self.play_anim("sleep", freeze=True)

        # 阶段 1：短暂闲置 → walk 溜达一下（可关闭）
        elif elapsed >= IDLE_WALK_SEC and self._idle_phase < 1:
            self._idle_phase = 1
            if self._walk_enabled:
                self._do_walk()

        self.root.after(1000, self._check_idle)

    def _do_walk(self):
        """播放 walk 动画并让窗口平移，走完后回 idle"""
        import random

        sw    = self.root.winfo_screenwidth()
        cur_x = self.root.winfo_x()
        cur_y = self.root.winfo_y()

        # 随机左右偏移 80–200 px，不超出屏幕
        dx       = random.choice([-1, 1]) * random.randint(80, 200)
        target_x = max(0, min(sw - self.win_w, cur_x + dx))
        distance = abs(target_x - cur_x)

        # 走路时间 = 距离 / 速度（约 2px/帧 @24fps）
        walk_frames = max(20, distance // 2)
        step_dx = (target_x - cur_x) / walk_frames
        interval_ms = max(16, 1000 // self.fps)

        # 往右走时镜像（动画默认朝左）
        self._mirror = (dx > 0)
        self.play_anim("walk")

        def move(i=0):
            # 如果被用户打断就停止
            if self._is_dragging or self._idle_phase == 0:
                self._mirror = False
                self.play_anim("idle")
                return
            if i >= walk_frames:
                # 走到目的地，回 idle
                self._mirror = False
                self.play_anim("idle")
                return
            nx = int(cur_x + step_dx * i)
            self.root.geometry(f"+{nx}+{cur_y}")
            self.root.after(interval_ms, lambda: move(i + 1))

        move()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    print("桌宠启动中...")
    PetWindow().run()