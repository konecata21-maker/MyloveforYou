"""Everything is drawn on one canvas so the video can fill the whole window."""
import math
import random
import shutil
import threading
import time
import tkinter as tk
import urllib.request

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageTk
except ImportError:
    cv2 = None

VIDEO_URL = "https://v1.pinimg.com/videos/mc/720p/4f/8a/ae/4f8aaed46863d2a8597eb89782f82314.mp4"
# dark: black tint, red text, white lines.  light: white tint, blue text, black lines.
THEMES = {"dark": {"text": "#ff2d3f", "line": "#ffffff", "base": (0, 0, 0)},
          "light": {"text": "#1546d8", "line": "#000000", "base": (255, 255, 255)}}
VIDEO = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
SOURCES = VIDEO | {".gif", ".png", ".jpg", ".jpeg", ".bmp", ".webp"}
DIM = 0.35  # how far the whole picture is pulled toward the theme colour
ROW = 28


def hexcolor(rgb):
    return "#%02x%02x%02x" % rgb


class Clip:
    """Plays a video, GIF or still picture; read() gives the next frame as a BGR array."""
    def __init__(self, path):
        self.video = path.suffix.lower() in VIDEO
        self.index = -1
        if self.video:
            self.cap = cv2.VideoCapture(str(path))
            if not self.cap.isOpened():
                raise OSError("cannot open " + path.name)
            self.delay = int(1000 / min(max(self.cap.get(cv2.CAP_PROP_FPS) or 25, 10), 25))
        else:
            self.image = Image.open(path)
            self.frames = getattr(self.image, "n_frames", 1)
            self.speed = max(self.image.info.get("duration", 100), 20)
            self.delay, self.started = 40, time.monotonic()

    def read(self):
        """The next frame, or None when the picture has not changed."""
        if self.video:
            ok, frame = self.cap.read()
            if not ok:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self.cap.read()
            return frame if ok else None
        index = int((time.monotonic() - self.started) * 1000 / self.speed) % self.frames
        if index == self.index:
            return None
        self.index = index
        self.image.seek(index)
        return cv2.cvtColor(np.array(self.image.convert("RGB")), cv2.COLOR_RGB2BGR)

    def close(self):
        if self.video:
            self.cap.release()


class Widget:
    box = (0, 0, 0, 0)

    def __init__(self, stage):
        self.stage = stage
        self.tag = f"w{len(stage.widgets)}"
        stage.widgets.append(self)

    def clear(self):
        self.stage.delete(self.tag)

    def text(self, x, y, value, size=11, anchor="w"):
        font, theme = ("Segoe UI", size, "bold"), self.stage.theme
        shadow = hexcolor(theme["base"])  # keeps the text readable over bright video
        self.stage.create_text(x + 1, y + 1, text=value, anchor=anchor, fill=shadow, font=font, tags=self.tag)
        self.stage.create_text(x, y, text=value, anchor=anchor, fill=theme["text"], font=font, tags=self.tag)

    def rect(self, box, fill="", stipple=""):
        self.stage.create_rectangle(*box, fill=fill, stipple=stipple,
                                    outline=self.stage.theme["line"], tags=self.tag)


class Label(Widget):
    def __init__(self, stage, value, size=11):
        super().__init__(stage)
        self.value, self.size = value, size

    def config(self, text):
        self.value = text
        self.draw()

    def draw(self):
        self.clear()
        x1, y1, x2, _ = self.box
        self.text(x1, y1, self.value[:max(int((x2 - x1) / (self.size * 0.8)), 4)], self.size)


class Button(Label):
    def __init__(self, stage, value, command):
        super().__init__(stage, value)
        self.command = command

    def draw(self):
        self.clear()
        x1, y1, x2, y2 = self.box
        self.rect(self.box)
        self.text((x1 + x2) / 2, (y1 + y2) / 2, self.value, 10, "center")

    def click(self, event):
        self.command()


class Slider(Widget):
    def __init__(self, stage, release=None, change=None):
        super().__init__(stage)
        self.value, self.release, self.change = 0.0, release, change

    def get(self):
        return self.value

    def set(self, value):
        self.value = min(max(float(value), 0), 1)
        if self.change:
            self.change(self.value)
        self.draw()

    def draw(self):
        self.clear()
        x1, y1, x2, y2 = self.box
        middle = (y1 + y2) / 2
        self.rect((x1, middle - 3, x2, middle + 3))
        self.rect((x1, middle - 3, x1 + (x2 - x1) * self.value, middle + 3), self.stage.theme["line"])

    def click(self, event):
        x1, _, x2, _ = self.box
        self.set((event.x - x1) / max(x2 - x1, 1))


class SongList(Widget):
    """Behaves like the parts of tk.Listbox that the player uses."""
    def __init__(self, stage, multi=False, on_select=None):
        super().__init__(stage)
        self.items, self.picked, self.top = [], set(), 0
        self.multi, self.on_select = multi, on_select

    def rows(self):
        return max(int((self.box[3] - self.box[1]) // ROW), 1)

    def delete(self, *_):
        self.items, self.picked = [], set()
        self.draw()

    def insert(self, _, *items):
        self.items.extend(items)
        self.draw()

    def get(self, index):
        return self.items[index]

    def curselection(self):
        return sorted(self.picked)

    def selection_set(self, index):
        self.picked.add(index)
        self.draw()

    def see(self, index):
        if not self.top <= index < self.top + self.rows():
            self.top = index
        self.draw()

    def scroll(self, amount):
        self.top += amount
        self.draw()

    def draw(self):
        self.clear()
        x1, y1, x2, _ = self.box
        self.rect(self.box)
        self.top = max(min(self.top, len(self.items) - self.rows()), 0)
        for row, index in enumerate(range(self.top, min(len(self.items), self.top + self.rows()))):
            y = y1 + row * ROW
            if index in self.picked:
                self.rect((x1, y, x2, y + ROW - 2), self.stage.theme["line"], "gray25")
            self.text(x1 + 8, y + ROW / 2 - 1, self.items[index][:max(int((x2 - x1) / 9), 4)])

    def click(self, event):
        index = self.top + int((event.y - self.box[1]) // ROW)
        if not 0 <= index < len(self.items):
            return
        if self.multi and event.state & 0x0004:  # Ctrl+click
            self.picked ^= {index}
        elif self.multi and event.state & 0x0001 and self.picked:  # Shift+click
            first = min(self.picked)
            self.picked = set(range(min(first, index), max(first, index) + 1))
        else:
            self.picked = {index}
        self.draw()
        if self.on_select:
            self.on_select()


class Stage(tk.Canvas):
    def __init__(self, root, folder, name):
        super().__init__(root, highlightthickness=0)
        self.folder = folder
        self.name, self.theme = name, THEMES[name]
        self.widgets, self.active = [], None
        self.clip, self.frame, self.photo, self.delay, self.phase = None, None, None, 40, 0.0
        self.drawn, self.failed = None, None
        self.picture = self.create_image(0, 0, anchor="nw")
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", self.let_go)
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind(event, self.wheel)
        if cv2 and not self.source():
            threading.Thread(target=self.download, daemon=True).start()

    def source(self):
        for ext in sorted(SOURCES):
            path = self.folder / f"background{ext}"
            if path.exists():
                return path

    def download(self):
        path = self.folder / "background.mp4"
        part = path.with_suffix(".part")
        try:
            request = urllib.request.Request(VIDEO_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as response:
                part.write_bytes(response.read())
            part.replace(path)
        except OSError as error:
            print("Video download failed:", error)

    def set_background(self, file):
        """Use a video, GIF or picture of your own as the backdrop."""
        if self.clip:
            self.clip.close()
        self.clip = self.frame = self.drawn = self.failed = None
        for old in self.folder.glob("background.*"):
            old.unlink(missing_ok=True)
        shutil.copy2(file, self.folder / f"background{file.suffix.lower()}")

    def find(self, event):
        for w in self.widgets:
            x1, y1, x2, y2 = w.box
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                return w

    def press(self, event):
        self.focus_set()
        self.active = self.find(event)
        if self.active and hasattr(self.active, "click"):
            self.active.click(event)

    def drag(self, event):
        if isinstance(self.active, Slider):
            self.active.click(event)

    def let_go(self, event):
        active, self.active = self.active, None
        if isinstance(active, Slider) and active.release:
            active.release()

    def wheel(self, event):
        target = self.find(event)
        if isinstance(target, SongList):
            target.scroll(-2 if event.num == 4 or event.delta > 0 else 2)

    def set_theme(self, name):
        self.name, self.theme = name, THEMES[name]

    def background(self):
        """Draw the backdrop so it covers the whole window edge to edge."""
        width, height = max(self.winfo_width(), 2), max(self.winfo_height(), 2)
        base = self.theme["base"]
        self.configure(bg=hexcolor(base))
        if not cv2:
            return
        if self.clip is None:
            path = self.source()
            if path and path != self.failed:
                try:
                    self.clip = Clip(path)
                    self.delay = self.clip.delay
                except Exception as error:  # unreadable file: show plain colour instead
                    print("Background failed:", error)
                    self.failed = path
        if self.clip is None:
            return
        frame = self.clip.read()
        if frame is not None:
            self.frame = frame
        key = (width, height, self.name)
        if self.frame is None or (frame is None and key == self.drawn):
            return
        self.drawn = key
        h, w = self.frame.shape[:2]
        scale = max(width / w, height / h)  # cover: fill the window, crop the overflow
        image = cv2.resize(self.frame, (math.ceil(w * scale), math.ceil(h * scale)))
        x, y = (image.shape[1] - width) // 2, (image.shape[0] - height) // 2
        image = image[y:y + height, x:x + width]
        image = cv2.addWeighted(image, 1 - DIM, image, 0, DIM * base[0])  # tint white or black
        self.photo = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))
        self.itemconfig(self.picture, image=self.photo)

    def animate(self, playing):
        self.background()
        self.delete("bars")
        width, height = self.winfo_width(), self.winfo_height()
        self.phase += 0.3
        if playing():
            for i in range(48):
                level = 2 + 8 * abs(math.sin(self.phase + i * 0.45)) + random.randint(0, 4)
                self.create_rectangle(i * width / 48 + 2, height - level, (i + 1) * width / 48 - 2,
                                      height, width=0, fill=self.theme["line"], tags="bars")
        self.after(self.delay, self.animate, playing)
