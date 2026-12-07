"""My Music: a small music player.  Install once:  pip install pygame-ce mutagen"""
import json
import shutil
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import pygame
from mutagen import File as AudioInfo

from extras import EventLog
from ui import SOURCES, THEMES, Button, Label, Slider, SongList, Stage, hexcolor

# next to the .exe when built, next to this file otherwise
BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
BUNDLE = Path(getattr(sys, "_MEIPASS", BASE))  # where files packed inside the .exe live
MUSIC = BASE / "music"
REMOVED = BASE / "removed_music"
DATA = BASE / "playlists.json"
TYPES = {".mp3", ".ogg", ".wav", ".flac"}
ALL = "All songs"
SETTINGS = BASE / "settings.json"


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def free_path(folder, name):
    """A path in folder that does not overwrite an existing file."""
    path, n = folder / name, 2
    while path.exists():
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path


class Player:
    def __init__(self, root):
        self.root = root
        MUSIC.mkdir(exist_ok=True)
        pygame.mixer.init()
        self.log = EventLog(BASE / "log.db")
        self.log.add("app start")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.playlists = self.load()
        self.songs, self.shown, self.queue = [], [], []
        self.current, self.paused, self.dragging = None, False, False
        self.offset, self.length = 0.0, 0.0
        self.build()
        self.refresh()
        self.tick()

    # ---------- saving ----------
    def load(self):
        if not DATA.exists():
            return {}
        try:
            return json.loads(DATA.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            shutil.copy(DATA, free_path(BASE, "playlists_backup.json"))
            return {}

    def save(self):
        temp = DATA.with_suffix(".tmp")
        temp.write_text(json.dumps(self.playlists, indent=2), encoding="utf-8")
        temp.replace(DATA)

    # ---------- window ----------
    def build(self):
        r = self.root
        r.title("My Music")
        r.geometry("1000x740")
        r.minsize(760, 560)
        try:
            r.iconbitmap(default=str(BUNDLE / "MyLoveforYOU.ico"))  # title bar + taskbar icon
        except tk.TclError:  # not Windows, or icon missing
            try:
                r.iconphoto(True, tk.PhotoImage(file=str(BUNDLE / "MyLoveforYOU.png")))
            except tk.TclError:
                pass
        try:
            theme = json.loads(SETTINGS.read_text())["theme"]
            assert theme in THEMES
        except Exception:  # first run or unreadable settings
            theme = "dark"
        c = self.stage = Stage(r, BASE, theme)
        c.pack(fill="both", expand=True)
        self.title = Label(c, "My Music", 18)
        self.lists = SongList(c, on_select=self.show)
        self.table = SongList(c, multi=True)
        self.search = tk.StringVar()
        self.entry = tk.Entry(c, textvariable=self.search, relief="flat", font=("Segoe UI", 12))
        self.search_label = Label(c, "Search")
        self.theme_button = Button(c, "", self.switch_theme)
        self.background_button = Button(c, "Background", self.pick_background)
        self.side = [Button(c, "New playlist", self.new_list), Button(c, "Delete playlist", self.delete_list)]
        self.actions = [Button(c, t, f) for t, f in (
            ("Add songs", self.add_songs), ("Remove", self.remove), ("Add to playlist", self.add_to_list),
            ("Refresh", self.refresh), ("History", self.history))]
        self.now = Label(c, "Nothing playing", 13)
        self.time = Label(c, "0:00 / 0:00")
        self.seek = Slider(c, release=self.release_seek)
        self.controls = [Button(c, "Back", lambda: self.step(-1)), Button(c, "Play", self.toggle),
                         Button(c, "Next", lambda: self.step(1))]
        self.play_button = self.controls[1]
        self.volume_label = Label(c, "Volume")
        self.volume = Slider(c, change=pygame.mixer.music.set_volume)
        self.layout(1000, 740)
        self.volume.set(0.7)
        self.fill_lists(ALL)
        self.search.trace_add("write", lambda *a: self.show())
        c.bind("<Configure>", lambda e: self.layout(e.width, e.height))
        c.bind("<Return>", lambda e: self.play_selected())
        c.bind("<Double-Button-1>", self.double_click)
        c.animate(lambda: bool(self.current) and not self.paused)

    def layout(self, w, h):
        c = self.stage
        self.title.box = (30, 42, 214, 60)
        self.lists.box = (26, 74, 210, h - 250)
        for i, button in enumerate(self.side):
            button.box = (28, h - 236 + i * 40, 208, h - 204 + i * 40)
        self.search_label.box = (248, 42, 310, 56)
        self.theme_button.box = (w - 140, 28, w - 30, 58)
        self.background_button.box = (w - 270, 28, w - 150, 58)
        self.theme_button.value = "Light mode" if c.name == "dark" else "Dark mode"
        self.table.box = (244, 74, w - 28, h - 204)
        step = (w - 272) / 5
        for i, button in enumerate(self.actions):
            button.box = (244 + i * step, h - 194, 236 + (i + 1) * step, h - 162)
        self.now.box = (32, h - 116, w - 32, h - 100)
        self.seek.box = (32, h - 94, w - 160, h - 74)
        self.time.box = (w - 144, h - 84, w - 24, h - 74)
        for i, button in enumerate(self.controls):
            button.box = (32 + i * 86, h - 62, 110 + i * 86, h - 30)
        self.volume_label.box = (w - 260, h - 46, w - 190, h - 30)
        self.volume.box = (w - 184, h - 56, w - 32, h - 36)
        for widget in c.widgets:
            widget.draw()
        color, base, line = c.theme["text"], hexcolor(c.theme["base"]), c.theme["line"]
        self.entry.config(bg=base, fg=color, insertbackground=color, highlightthickness=1,
                          highlightbackground=line, highlightcolor=line)
        c.delete("entry")
        c.create_window(316, 28, anchor="nw", window=self.entry, width=w - 600, height=30, tags="entry")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background=base, fieldbackground=base, foreground=color)
        style.configure("Treeview.Heading", background=base, foreground=color)

    def switch_theme(self):
        self.stage.set_theme("light" if self.stage.name == "dark" else "dark")
        SETTINGS.write_text(json.dumps({"theme": self.stage.name}))
        self.log.add("theme", self.stage.name)
        self.layout(self.stage.winfo_width(), self.stage.winfo_height())

    def pick_background(self):
        file = filedialog.askopenfilename(title="Pick a background", filetypes=[
            ("Video, GIF or picture", " ".join("*" + e for e in sorted(SOURCES)))])
        if file:
            self.stage.set_background(Path(file))
            self.log.add("background", Path(file).name)

    def double_click(self, event):
        widget = self.stage.find(event)
        if widget is self.table:
            self.play_selected()
        elif widget and hasattr(widget, "click"):  # fast clicks on buttons still count
            self.stage.press(event)

    def release_seek(self):
        self.seek_done()
        self.dragging = False

    # ---------- lists ----------
    def fill_lists(self, select):
        names = [ALL] + sorted(self.playlists)
        self.lists.delete(0, "end")
        self.lists.insert("end", *names)
        self.lists.selection_set(names.index(select))
        self.view = select

    def refresh(self):
        self.songs = sorted((p.relative_to(MUSIC).as_posix() for p in MUSIC.rglob("*")
                             if p.is_file() and p.suffix.lower() in TYPES), key=str.lower)
        self.show()

    def show(self):
        picked = self.lists.curselection()
        if picked:
            self.view = self.lists.get(picked[0])
        base = self.songs if self.view == ALL else [
            s for s in self.playlists.get(self.view, []) if s in self.songs]
        query = self.search.get().strip().lower()
        self.shown = [s for s in base if query in Path(s).stem.lower()]
        self.table.delete(0, "end")
        for song in self.shown:
            self.table.insert("end", Path(song).stem)
        if self.current in self.shown:
            self.table.see(self.shown.index(self.current))
            self.table.selection_set(self.shown.index(self.current))

    def selected(self):
        return [self.shown[i] for i in self.table.curselection()]

    def new_list(self):
        name = (simpledialog.askstring("New playlist", "Playlist name:") or "").strip()
        if not name:
            return
        if name == ALL or name in self.playlists:
            messagebox.showinfo("New playlist", "That name is already used.")
            return
        self.playlists[name] = []
        self.log.add("new playlist", name)
        self.save()
        self.fill_lists(name)
        self.show()

    def delete_list(self):
        if self.view != ALL and messagebox.askyesno("Delete playlist", f"Delete “{self.view}”?"):
            del self.playlists[self.view]
            self.log.add("delete playlist", self.view)
            self.save()
            self.fill_lists(ALL)
            self.show()

    def add_to_list(self):
        songs = self.selected()
        if not songs or not self.playlists:
            messagebox.showinfo("Add to playlist", "Make a playlist, then select songs first.")
            return
        menu = tk.Menu(self.root, tearoff=0)
        for name in sorted(self.playlists):
            def add(name=name):
                items = self.playlists[name]
                items.extend(s for s in songs if s not in items)
                self.log.add("add to " + name, ", ".join(songs))
                self.save()
            menu.add_command(label=name, command=add)
        menu.tk_popup(*self.root.winfo_pointerxy())

    def add_songs(self):
        files = filedialog.askopenfilenames(
            title="Add songs", filetypes=[("Music", "*.mp3 *.ogg *.wav *.flac")])
        for file in map(Path, files):
            if MUSIC in file.resolve().parents:
                continue
            try:
                shutil.copy2(file, free_path(MUSIC, file.name))
                self.log.add("add song", file.name)
            except OSError as error:
                messagebox.showerror("Could not add song", str(error))
        self.refresh()

    def remove(self):
        songs = self.selected()
        if not songs:
            return
        if self.view != ALL:
            self.playlists[self.view] = [s for s in self.playlists[self.view] if s not in songs]
            self.log.add("remove from " + self.view, ", ".join(songs))
        else:
            if not messagebox.askyesno("Remove", f"Move {len(songs)} song(s) to removed_music?"):
                return
            REMOVED.mkdir(exist_ok=True)
            for song in songs:
                if song == self.current:
                    self.stop()
                try:
                    shutil.move(MUSIC / song, free_path(REMOVED, Path(song).name))
                    self.log.add("remove song", song)
                except OSError as error:
                    messagebox.showerror("Could not remove song", str(error))
                    continue
                for name, items in self.playlists.items():
                    self.playlists[name] = [s for s in items if s != song]
        self.save()
        self.refresh()

    def history(self):
        window = tk.Toplevel(self.root)
        window.title("History")
        window.geometry("640x400")
        table = ttk.Treeview(window, columns=("time", "action", "detail"), show="headings")
        for name, width in (("time", 150), ("action", 130), ("detail", 340)):
            table.heading(name, text=name.title())
            table.column(name, width=width)
        for row in self.log.recent():
            table.insert("", "end", values=row)
        table.pack(fill="both", expand=True)

    def close(self):
        self.log.add("app close")
        self.root.destroy()

    # ---------- playback ----------
    def play(self, song):
        try:
            pygame.mixer.music.load(MUSIC / song)
            pygame.mixer.music.play()
        except (pygame.error, OSError) as error:
            self.stop()
            messagebox.showerror("Can’t play this song", f"{song}\n{error}")
            self.log.add("error", f"{song}: {error}")
            return
        try:
            self.length = AudioInfo(MUSIC / song).info.length
        except Exception:  # damaged tags: play without a length
            self.length = 0
        self.current, self.paused, self.offset = song, False, 0
        self.log.add("play", song)
        self.now.config(text=Path(song).stem)
        self.play_button.config(text="Pause")
        self.show()

    def play_selected(self):
        songs = self.selected()
        if songs:
            self.queue = list(self.shown)
            self.play(songs[0])

    def toggle(self):
        if not self.current:
            if self.selected():
                self.play_selected()
            else:
                self.step(1)
            return
        self.paused = not self.paused
        self.log.add("pause" if self.paused else "resume", self.current)
        if self.paused:
            pygame.mixer.music.pause()
        else:
            pygame.mixer.music.unpause()
        self.play_button.config(text="Play" if self.paused else "Pause")

    def step(self, direction):
        queue = [s for s in self.queue if s in self.songs] or list(self.shown)
        if not queue:
            return
        self.queue = queue
        index = queue.index(self.current) + direction if self.current in queue else 0
        self.play(queue[index % len(queue)])

    def seek_done(self):
        if not self.current or not self.length:
            return
        target = self.seek.get() * max(self.length - 1, 0)
        try:
            pygame.mixer.music.play(start=target)
        except pygame.error:  # some formats cannot seek
            return
        self.offset = target
        if self.paused:
            pygame.mixer.music.pause()

    def stop(self):
        pygame.mixer.music.stop()
        pygame.mixer.music.unload()  # frees the file so it can be moved
        self.current, self.paused = None, False
        self.now.config(text="Nothing playing")
        self.play_button.config(text="Play")
        self.time.config(text="0:00 / 0:00")
        self.seek.set(0)

    def tick(self):
        self.root.after(300, self.tick)
        if not self.current or self.paused or self.stage.active is self.seek:
            return
        if not pygame.mixer.music.get_busy():
            self.step(1)
            return
        position = self.offset + max(pygame.mixer.music.get_pos(), 0) / 1000
        if self.length:
            self.seek.set(min(position / self.length, 1))
        self.time.config(text=f"{clock(position)} / {clock(self.length)}")


if __name__ == "__main__":
    window = tk.Tk()
    Player(window)
    window.mainloop()
