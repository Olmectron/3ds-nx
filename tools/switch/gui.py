#!/usr/bin/env python3
"""3ds-nx: a window for the Switch build. It checks what's installed (devkitPro and its Switch packages, Pillow, hacBrewPack,
nx-hbloader, your prod.keys) with a button to get what's missing, and runs the steps for a game: extract the dump, find its entry
points, build the NRO (build_switch.py, which recompiles to C itself when it has to), make a forwarder NSP, and send it all to the
console by FTP. Only Python's standard library (Tkinter); start it with 3ds-nx.bat or  python tools/switch/gui.py .

Settings are kept in ~/.3ds-nx/gui.json; the keys you fetch from the console go to ~/.3ds-nx/prod.keys, never into the repository."""
import ftplib
import io
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import webbrowser

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_core  # noqa: E402  (what this window shares with gui_material.py: settings, the checks, the downloads)
from gui_core import (ARCHIVES, DKP_PACKAGES, HOME, LINKS, NXTOOLS, ROOT, SETTINGS, WIN, check_items, clock, default_settings,  # noqa: E402,F401
                      dkp_path, load_settings, save_settings)

BACKENDS = {'OpenGL': 'gl', 'deko3d (experimental)': 'deko3d'}  # the Game tab's "Graphics": build_switch.py's --backend (Switch only)
TARGETS = {'Switch': ['switch'], 'Switch 2': ['switch2'], 'Both': ['switch', 'switch2']}  # the Game tab's choice: build_switch.py's --target
OLD_TARGETS = {'Las dos': 'Both'}  # (what older versions of this window saved)

# the looks: nx2-recomp's window (light, white cards, an indigo head), so the two tools read as one family
BG, CARD, INK, SOFT, LINE = '#F3F4F8', '#FFFFFF', '#1F2330', '#667085', '#E3E6EE'
PRIMARY, PRIMARY_DARK, PRIMARY_SOFT = '#3F51B5', '#303F9F', '#E8EAF6'
GOOD, BAD, WARN, OFF = '#2E7D32', '#C62828', '#B26A00', '#B0B5C3'
FONT = 'Segoe UI' if WIN else 'Helvetica'


# ---------------------------------------------------------------- the window
class Segmented(tk.Frame):
    """One choice of a few, as a row of flat buttons: the chosen one filled."""

    def __init__(self, parent, var, choices):
        super().__init__(parent, bg=LINE, padx=1, pady=1)
        self.var, self.buttons = var, {}
        for value, text in choices:
            b = tk.Label(self, text=text, font=(FONT, 10), padx=16, pady=6, cursor='hand2')
            b.pack(side='left', padx=(0, 1))
            b.bind('<Button-1>', lambda e, v=value: self.var.set(v))
            self.buttons[value] = b
        var.trace_add('write', lambda *a: self.paint())
        self.paint()

    def paint(self):
        for value, b in self.buttons.items():
            on = self.var.get() == value
            b.configure(bg=PRIMARY if on else CARD, fg='white' if on else INK)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('3ds-nx: 3DS → Switch')
        self.configure(bg=BG)
        self.geometry(f'1040x{max(620, min(860, self.winfo_screenheight() - 90))}')
        self.minsize(900, 600)
        self.s = load_settings()
        self.q = queue.Queue()
        self.busy = False
        self.vars = {k: tk.StringVar(value=str(v)) for k, v in self.s.items()}
        for k, v in self.vars.items():
            v.trace_add('write', lambda *_a, k=k: self.setting_changed(k))
        self.styles()

        head = tk.Frame(self, bg=PRIMARY)
        head.pack(fill='x')
        tk.Label(head, text='3ds-nx', bg=PRIMARY, fg='white', font=(FONT, 16, 'bold')).pack(side='left', padx=(20, 10), pady=12)
        tk.Label(head, text='your 3DS games, as homebrew for Switch and Switch 2', bg=PRIMARY, fg='#C5CAE9', font=(FONT, 10)).pack(side='left')
        self.tabs_bar = tk.Frame(self, bg=PRIMARY_DARK)
        self.tabs_bar.pack(fill='x')
        self.pages, self.tab_labels, self.canvases, self.current = {}, {}, {}, 'req'
        self.status_panel()  # (packed at the bottom first, so the pages take what is left)
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill='both', expand=True)
        inner = {}
        for key, text in (('req', '1. Requirements'), ('game', '2. Game'), ('console', '3. Console')):
            lab = tk.Label(self.tabs_bar, text=text, bg=PRIMARY_DARK, fg='#C5CAE9', font=(FONT, 10, 'bold'), padx=18, pady=9, cursor='hand2')
            lab.pack(side='left')
            lab.bind('<Button-1>', lambda e, k=key: self.show(k))
            self.tab_labels[key] = lab
            inner[key] = self.scrolled(key)
        self.req_tab, self.game_tab, self.console_tab = inner['req'], inner['game'], inner['console']
        self.build_game_tab()
        self.build_console_tab()
        self.refresh_requirements()
        self.show('req')
        self.idle('Check the requirements, choose your dump and follow the steps.')
        self.bind_all('<MouseWheel>', self.wheel)
        self.bind_all('<Button-4>', self.wheel)
        self.bind_all('<Button-5>', self.wheel)
        self.after(100, self.pump)

    # -- looks
    def styles(self):
        st = ttk.Style(self)
        st.theme_use('clam')
        st.configure('.', font=(FONT, 10), background=CARD, foreground=INK)
        st.configure('TEntry', fieldbackground='white', bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=5)
        st.configure('Primary.TButton', background=PRIMARY, foreground='white', font=(FONT, 11, 'bold'), padding=(22, 10), borderwidth=0, focuscolor=PRIMARY)
        st.map('Primary.TButton', background=[('disabled', '#B7BEDF'), ('active', PRIMARY_DARK)], foreground=[('disabled', 'white')])
        st.configure('Soft.TButton', background=PRIMARY_SOFT, foreground=PRIMARY_DARK, font=(FONT, 10), padding=(14, 7), borderwidth=0, focuscolor=PRIMARY_SOFT)
        st.map('Soft.TButton', background=[('disabled', '#EEF0F6'), ('active', '#D5D9F0')], foreground=[('disabled', '#A9AEC0')])
        st.configure('Step.TButton', background=PRIMARY_SOFT, foreground=PRIMARY_DARK, font=(FONT, 10), padding=(14, 6), borderwidth=0, focuscolor=PRIMARY_SOFT,
                     anchor='w')
        st.map('Step.TButton', background=[('disabled', '#EEF0F6'), ('active', '#D5D9F0')], foreground=[('disabled', '#A9AEC0')])
        st.configure('Text.TButton', background=CARD, foreground=PRIMARY, font=(FONT, 10), padding=(8, 5), borderwidth=0, focuscolor=CARD)
        st.map('Text.TButton', background=[('active', PRIMARY_SOFT)], foreground=[('disabled', '#A9AEC0')])
        for name, color in (('Bar', PRIMARY), ('Good', GOOD), ('Bad', BAD)):
            st.configure(name + '.Horizontal.TProgressbar', troughcolor=LINE, background=color, bordercolor=LINE, lightcolor=color, darkcolor=color,
                         thickness=12)
        st.configure('Vertical.TScrollbar', background='#D5D9E4', troughcolor=BG, bordercolor=BG, lightcolor='#D5D9E4', darkcolor='#D5D9E4',
                     arrowcolor=SOFT, relief='flat')

    def scrolled(self, key):
        """A page: its inside scrolls when the window is too short for it (the bar shows only then). Returns the inside."""
        page = tk.Frame(self.body, bg=BG)
        canvas = tk.Canvas(page, bg=BG, highlightthickness=0, yscrollincrement=24)
        sb = ttk.Scrollbar(page, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side='left', fill='both', expand=True)
        inner = tk.Frame(canvas, bg=BG)
        win = canvas.create_window(0, 0, window=inner, anchor='nw')
        shown = [False]

        def fit(_e=None):
            canvas.itemconfigure(win, width=canvas.winfo_width())
            canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), inner.winfo_reqheight()))
            need = inner.winfo_reqheight() > canvas.winfo_height() > 1
            if need != shown[0]:
                shown[0] = need
                if need:
                    sb.pack(side='right', fill='y', before=canvas)
                else:
                    sb.pack_forget()
                    canvas.yview_moveto(0)

        canvas.bind('<Configure>', fit)
        inner.bind('<Configure>', fit)
        self.pages[key], self.canvases[key] = page, canvas
        return inner

    def wheel(self, e):
        if e.widget is self.log:
            return
        c = self.canvases[self.current]
        if c.bbox('all') and c.bbox('all')[3] > c.winfo_height():
            c.yview_scroll(-2 if (getattr(e, 'delta', 0) > 0 or e.num == 4) else 2, 'units')

    def show(self, key):
        self.current = key
        for k, page in self.pages.items():
            page.pack_forget()
            self.tab_labels[k].configure(bg=PRIMARY_DARK, fg='#C5CAE9')
        self.pages[key].pack(fill='both', expand=True)
        self.tab_labels[key].configure(bg=BG, fg=PRIMARY_DARK)

    def card(self, parent, number, title, hint=None):
        """A white panel with a heading; returns its inside."""
        outer = tk.Frame(parent, bg=LINE, padx=1, pady=1)
        outer.pack(fill='x', padx=20, pady=(12, 0))
        inner = tk.Frame(outer, bg=CARD, padx=16, pady=12)
        inner.pack(fill='x')
        head = tk.Frame(inner, bg=CARD)
        head.pack(fill='x', pady=(0, 8))
        if number:
            tk.Label(head, text=str(number), bg=PRIMARY, fg='white', font=(FONT, 9, 'bold'), width=2).pack(side='left', padx=(0, 8))
        tk.Label(head, text=title, bg=CARD, fg=INK, font=(FONT, 11, 'bold')).pack(side='left')
        if hint:
            tk.Label(head, text=hint, bg=CARD, fg=SOFT, font=(FONT, 9)).pack(side='left', padx=10)
        return inner

    def label(self, parent, text, soft=False, **kw):
        return tk.Label(parent, text=text, bg=CARD, fg=SOFT if soft else INK, font=(FONT, 9 if soft else 10), **kw)

    # -- what is being done, always in view: the step of how many, a bar, and the output (under "Show details")
    def status_panel(self):
        outer = tk.Frame(self, bg=LINE, pady=1)
        outer.pack(side='bottom', fill='x')
        p = tk.Frame(outer, bg=CARD, padx=20, pady=12)
        p.pack(fill='x')
        self.steps_row = tk.Frame(p, bg=CARD)
        self.steps_row.pack(fill='x')
        row = tk.Frame(p, bg=CARD)
        row.pack(fill='x', pady=(8, 2))
        self.headline = tk.Label(row, text='', bg=CARD, fg=INK, font=(FONT, 12, 'bold'), anchor='w')
        self.headline.pack(side='left')
        self.percent = tk.Label(row, text='', bg=CARD, fg=PRIMARY, font=(FONT, 12, 'bold'))
        self.percent.pack(side='right')
        self.bar = ttk.Progressbar(p, style='Bar.Horizontal.TProgressbar', maximum=1000)
        self.bar.pack(fill='x', pady=(2, 4))
        row = tk.Frame(p, bg=CARD)
        row.pack(fill='x')
        self.status = tk.Label(row, text='', bg=CARD, fg=SOFT, font=(FONT, 9), anchor='w')
        self.status.pack(side='left')
        self.more = ttk.Button(row, text='Show details', style='Text.TButton', command=self.toggle_log)
        self.more.pack(side='right')
        ttk.Button(row, text='Clear', style='Text.TButton', command=self.clear_log).pack(side='right', padx=(0, 6))
        self.log_frame = tk.Frame(p, bg=CARD)
        self.log = tk.Text(self.log_frame, height=9, wrap='word', state='disabled', font=('Consolas', 9), bg='#FAFBFD', fg=INK, relief='flat',
                           highlightthickness=1, highlightbackground=LINE, padx=8, pady=6)
        self.log.tag_configure('head', foreground=PRIMARY_DARK, font=('Consolas', 9, 'bold'))
        self.log.tag_configure('bad', foreground=BAD, font=('Consolas', 9, 'bold'))
        sb = ttk.Scrollbar(self.log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.log.pack(side='left', fill='both', expand=True)
        self.log_open, self.log_auto = False, True
        self.step_names, self.step_i, self.doing, self.began, self.spinning = [], 0, '', time.time(), False

    def toggle_log(self, want=None):
        self.log_open = (not self.log_open) if want is None else want
        if self.log_open:
            self.log_frame.pack(fill='both', expand=True, pady=(8, 0))
            self.more.configure(text='Hide details')
        else:
            self.log_frame.pack_forget()
            self.more.configure(text='Show details')

    def clear_log(self):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

    def say(self, text):
        if self.log_auto:  # the output opens by itself once per task: closed by hand, it stays closed until the next one
            self.log_auto = False
            self.toggle_log(True)
        mark = text.lstrip('\n')
        tag = ('bad',) if mark.startswith('***') or 'SIZE MISMATCH!' in mark else ('head',) if mark.startswith('===') else ()
        self.log.configure(state='normal')
        self.log.insert('end', text, tag)
        self.log.see('end')
        self.log.configure(state='disabled')

    def draw_steps(self, names, current, failed=False):
        for w in self.steps_row.winfo_children():
            w.destroy()
        if len(names) < 2:
            tk.Frame(self.steps_row, bg=CARD, height=1).pack()  # (an emptied frame keeps its old height otherwise)
            return
        for i, name in enumerate(names, 1):
            done, now = i < current, i == current
            color = (BAD if failed else PRIMARY) if now else (GOOD if done else OFF)
            tk.Label(self.steps_row, text='✓' if done else str(i), bg=color, fg='white', font=(FONT, 8, 'bold'), width=2).pack(side='left')
            tk.Label(self.steps_row, text=name, bg=CARD, fg=INK if now or done else '#9AA1B2', font=(FONT, 9, 'bold' if now else 'normal')).pack(side='left', padx=(5, 0))
            if i < len(names):
                tk.Label(self.steps_row, text='――', bg=CARD, fg=GOOD if done else LINE, font=(FONT, 8)).pack(side='left', padx=4)

    def spin(self, on):
        if on and not self.spinning:
            self.bar.configure(mode='indeterminate')
            self.bar.start(12)
        elif not on and self.spinning:
            self.bar.stop()
        self.spinning = on

    def idle(self, text):
        self.draw_steps([], 0)
        self.headline.configure(text=text, fg=INK)
        self.percent.configure(text='')
        self.status.configure(text='')
        self.spin(False)
        self.bar.configure(style='Bar.Horizontal.TProgressbar', mode='determinate', value=0)

    def begin(self, what):
        """a task starts (the caller has checked nothing else runs)"""
        self.busy = True
        self.step_names, self.step_i, self.doing, self.began, self.log_auto = [], 0, what, time.time(), True
        self.draw_steps([], 0)
        self.headline.configure(text=(what or 'Starting') + '…', fg=INK)
        self.percent.configure(text='')
        self.status.configure(text='')
        self.bar.configure(style='Bar.Horizontal.TProgressbar', value=0)
        self.spin(True)

    def progress(self, text):
        """the line under the bar; when it ends in a percentage (a download, a file being sent) the bar shows it"""
        self.status.configure(text=text)
        m = re.search(r'(\d+)%$', text)
        if m:
            self.spin(False)
            self.bar.configure(mode='determinate', value=int(m.group(1)) * 10)
            self.percent.configure(text=f'{m.group(1)} %')
        else:
            self.percent.configure(text='')
            if self.busy:
                self.spin(True)

    def finish(self, ok, more):
        self.spin(False)
        self.percent.configure(text='')
        took = clock(time.time() - self.began)
        if ok:
            self.draw_steps(self.step_names, len(self.step_names) + 1)
            if more:
                return  # the next task follows at once (All: the upload)
            self.headline.configure(text='Done.' if len(self.step_names) > 1 or not self.doing else f'{self.doing}: done.', fg=GOOD)
            self.bar.configure(style='Good.Horizontal.TProgressbar', mode='determinate', value=1000)
            self.status.configure(text=f'Took {took}.')
        else:
            self.draw_steps(self.step_names, self.step_i, failed=True)
            self.headline.configure(text=f'Could not finish: {self.doing or "failed to start"}.', fg=BAD)
            self.bar.configure(style='Bad.Horizontal.TProgressbar', mode='determinate', value=1000)
            self.status.configure(text='See the details.')
            self.toggle_log(True)

    # -- settings
    def setting_changed(self, k):
        self.s[k] = self.vars[k].get()
        save_settings(self.s)
        if k == 'dump' and self.s['dump'] and not self.s['name']:
            self.vars['name'].set(re.sub(r'[^a-z0-9]+', '', os.path.splitext(os.path.basename(self.s['dump']))[0].lower())[:24])

    # -- the requirements tab
    def refresh_requirements(self):
        for w in self.req_tab.winfo_children():
            w.destroy()
        c = self.card(self.req_tab, None, 'What is needed', 'optional items are only needed for what their row says')
        row = tk.Frame(c, bg=CARD)
        row.pack(fill='x')
        self.label(row, 'devkitPro in:').pack(side='left')
        ttk.Entry(row, textvariable=self.vars['devkitpro'], width=40).pack(side='left', padx=10)
        ttk.Button(row, text='Check again', style='Soft.TButton', command=self.refresh_requirements).pack(side='left')
        grid = tk.Frame(c, bg=CARD)
        grid.pack(fill='x', pady=(12, 0))
        grid.columnconfigure(3, weight=1)
        all_ok = True
        for r, (name, use, ok, detail, fixes) in enumerate(check_items(self.s)):
            required = not gui_core.is_optional(name)
            all_ok &= ok or not required
            short = detail if len(detail) < 60 else '…' + detail[-57:]
            tk.Frame(grid, bg=LINE, height=1).grid(row=2 * r, column=0, columnspan=4, sticky='ew')
            tk.Label(grid, text='✓' if ok else ('✕' if required else '–'), bg=GOOD if ok else (BAD if required else OFF), fg='white',
                     font=(FONT, 9, 'bold'), width=2).grid(row=2 * r + 1, column=0, sticky='w', padx=(0, 10), pady=5)
            nf = tk.Frame(grid, bg=CARD)
            nf.grid(row=2 * r + 1, column=1, sticky='w')
            self.label(nf, name).pack(anchor='w')
            self.label(grid, f'for {use}', soft=True).grid(row=2 * r + 1, column=2, sticky='w', padx=12)
            if ok:
                self.label(grid, short, soft=True).grid(row=2 * r + 1, column=3, sticky='w')
            else:
                self.label(nf, short, soft=True, wraplength=280, justify='left').pack(anchor='w')
                bf = tk.Frame(grid, bg=CARD)
                bf.grid(row=2 * r + 1, column=3, sticky='w')
                for i, (label, action) in enumerate(fixes):
                    ttk.Button(bf, text=label, style='Text.TButton' if i or action[0] == 'url' else 'Soft.TButton',
                               command=lambda a=action: self.fix(a)).pack(side='left', padx=(0, 4))
        tk.Frame(grid, bg=LINE, height=1).grid(row=2 * r + 2, column=0, columnspan=4, sticky='ew')
        msg = ('Everything needed to build is installed.' if all_ok else
               'Something required is missing (✕): use the button on its row, then "Check again".')
        tk.Label(c, text=msg, bg=CARD, fg=GOOD if all_ok else BAD, font=(FONT, 10, 'bold')).pack(anchor='w', pady=(10, 0))
        row = tk.Frame(c, bg=CARD)
        row.pack(fill='x', pady=(2, 0))
        self.label(row, 'The dump must be decrypted (.3ds/.cci). To decrypt it: Batch CIA 3DS Decryptor or GodMode9.', soft=True).pack(side='left')
        ttk.Button(row, text='Dump decryptor (page)', style='Text.TButton',
                   command=lambda: webbrowser.open(LINKS['decrypt'])).pack(side='left', padx=8)
        tk.Frame(self.req_tab, bg=BG, height=14).pack()

    def fix(self, action):
        kind = action[0]
        if kind == 'url':
            webbrowser.open(action[1])
        elif kind == 'pick_file':
            p = filedialog.askopenfilename(title='Choose file')
            if p:
                self.vars[action[1]].set(p)
                self.refresh_requirements()
        elif kind == 'pick_dir':
            p = filedialog.askdirectory(title='Choose folder')
            if p:
                self.vars[action[1]].set(p)
                self.refresh_requirements()
        elif kind == 'pip':
            self.run_steps([('Installing ' + action[1], [sys.executable, '-m', 'pip', 'install', '--user', action[1]])], then=self.refresh_requirements)
        elif kind == 'devkitpro':
            self.background('devkitPro', self.get_devkitpro)
        elif kind == 'pacman':
            self.install_packages()
        elif kind == 'ounce':
            self.install_ounce()
        elif kind == 'hacbrewpack':
            self.background('hacBrewPack', self.get_hacbrewpack)
        elif kind == 'hbloader':
            self.background('nx-hbloader', self.get_hbloader)
        elif kind == 'keys_ftp':
            self.background('prod.keys', self.get_keys)
        elif kind == 'sysarc':
            src = filedialog.askdirectory(title="The 0004009b folder GodMode9 copied from your 3DS (or Azahar's user folder)")
            if src:
                self.background('System files', lambda: self.import_archives(src))

    def install_packages(self):
        bash = dkp_path(self.s, 'msys2', 'usr', 'bin', 'bash.exe' if WIN else 'bash')
        cmd = f'pacman -S --needed --noconfirm {DKP_PACKAGES}'
        if WIN and os.path.isfile(bash):
            # in a console of its own: pacman may ask, and its progress is easier to follow there
            subprocess.Popen([bash, '-lc', f'export DEVKITPRO=/opt/devkitpro; {cmd}; echo; read -p "Done. Press Enter to close"'],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            self.out(f'A console opened with: {cmd}\nWhen it finishes, press "Check again".\n')
        elif not WIN:
            self.out(f'In a terminal:  sudo dkp-pacman -S --needed {DKP_PACKAGES}\n')
        else:
            messagebox.showinfo('devkitPro', 'Install devkitPro first (the row above); its installer brings the console for the packages.')

    def install_ounce(self):
        """ounce-devkit's own install.sh (it adds its package repository and signing key to devkitPro's pacman, then installs libounce,
        ouncevk and libkaihen), in a console of its own, where it shows what it does"""
        bash = dkp_path(self.s, 'msys2', 'usr', 'bin', 'bash.exe' if WIN else 'bash')
        cmd = f'curl -fsSL {LINKS["ounce_install"]} -o /tmp/ounce-install.sh && sh /tmp/ounce-install.sh'
        if WIN and os.path.isfile(bash):
            if not messagebox.askokcancel('ounce-devkit', 'This downloads and runs the ounce-devkit installer (github.com/ouncebrew/ounce-devkit): '
                                          "it adds its package repository and signing key to devkitPro's pacman, and installs libounce, ouncevk and "
                                          'libkaihen.\n\nContinue?'):
                return
            subprocess.Popen([bash, '-lc', f'export DEVKITPRO=/opt/devkitpro; {cmd}; echo; read -p "Done. Press Enter to close"'],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            self.out(f'A console opened with: {cmd}\nWhen it finishes, press "Check again".\n')
        elif not WIN:
            self.out(f'In a terminal (with dkp-pacman installed):  {cmd}\n')
        else:
            messagebox.showinfo('devkitPro', 'Install devkitPro first (the row above); its installer brings the console for the packages.')

    def import_archives(self, src):
        gui_core.import_archives(src, self.out)

    # -- downloads (gui_core's, with this window's log and status line)
    def status_line(self, text):
        self.q.put(('status', text))

    def get_devkitpro(self):
        gui_core.get_devkitpro(self.out, self.status_line)

    def get_hacbrewpack(self):
        dest = gui_core.get_hacbrewpack(self.out, self.status_line)
        if dest:
            self.q.put(('set', 'hacbrewpack', dest))

    def get_hbloader(self):
        self.q.put(('set', 'hbloader', gui_core.get_hbloader(self.out, self.status_line)))

    def get_keys(self):
        gui_core.get_keys(self.s, self.out)

    # -- the game tab
    def build_game_tab(self):
        c = self.card(self.game_tab, None, 'The game', 'your own dump, decrypted, and the console it is built for')
        f = tk.Frame(c, bg=CARD)
        f.pack(fill='x')
        f.columnconfigure(1, weight=1)

        def row(r, label, key, browse=None):
            self.label(f, label).grid(row=r, column=0, sticky='w', pady=3)
            ttk.Entry(f, textvariable=self.vars[key]).grid(row=r, column=1, sticky='ew', padx=(12, 0))
            if browse:
                ttk.Button(f, text='Choose…', style='Text.TButton', command=browse).grid(row=r, column=2, padx=(6, 0))

        row(0, 'Decrypted dump (.3ds/.cci)', 'dump',
            lambda: self.vars['dump'].set(filedialog.askopenfilename(filetypes=[('3DS dump', '*.3ds *.cci'), ('All', '*.*')]) or self.s['dump']))
        row(1, 'Short name (games/<name>)', 'name')
        row(2, 'Build folder', 'work', lambda: self.vars['work'].set(filedialog.askdirectory() or self.s['work']))
        self.label(f, "(a short path: Windows doesn't allow more than 260 characters)", soft=True).grid(row=3, column=1, sticky='w', padx=(12, 0))

        self.label(f, 'Console').grid(row=4, column=0, sticky='w', pady=(8, 0))
        tf = tk.Frame(f, bg=CARD)
        tf.grid(row=4, column=1, columnspan=2, sticky='w', padx=(12, 0), pady=(8, 0))
        if self.vars['target'].get() in OLD_TARGETS:
            self.vars['target'].set(OLD_TARGETS[self.vars['target'].get()])
        if self.vars['target'].get() not in TARGETS:
            self.vars['target'].set('Switch')
        Segmented(tf, self.vars['target'], [(t, t) for t in TARGETS]).pack(side='left')
        self.label(tf, 'Switch 2 needs ounce-devkit (Requirements tab); its NRO is named <name>-switch2.nro', soft=True,
                   wraplength=380, justify='left').pack(side='left', padx=12)

        self.label(f, 'Graphics (Switch)').grid(row=5, column=0, sticky='w', pady=(8, 0))
        bf = tk.Frame(f, bg=CARD)
        bf.grid(row=5, column=1, columnspan=2, sticky='w', padx=(12, 0), pady=(8, 0))
        if self.vars['backend'].get() not in BACKENDS:
            self.vars['backend'].set('OpenGL')
        Segmented(bf, self.vars['backend'], [(b, b) for b in BACKENDS]).pack(side='left')
        self.label(bf, 'deko3d: no shader compiling on the console (they are compiled here: Console tab); its NRO is named <name>-dk.nro',
                   soft=True, wraplength=380, justify='left').pack(side='left', padx=12)

        c = self.card(self.game_tab, None, 'Steps', 'one by one, or "All": extracts if not done yet, finds entries, builds and sends')
        ttk.Button(c.winfo_children()[0], text='All (1 to 3 and 5)', style='Primary.TButton', command=self.step_all).pack(side='right')
        steps = tk.Frame(c, bg=CARD)
        steps.pack(fill='x')
        buttons = [
            ('1. Extract the dump', self.step_extract, "copies the game's code and data to games/<name>"),
            ('2. Find entries', self.step_entries, 'code only reached by hand (videos): without this the game stops there'),
            ('3. Build the NRO', self.step_build, 'translates to C if needed, builds and lays out the folder for the SD'),
            ('4. NSP forwarder', self.step_nsp, 'an icon on the HOME menu (needs hacBrewPack, nx-hbloader and your prod.keys)'),
            ('5. Send to the console', self.step_upload, "by FTP: the NRO, the game's data and the NSP if there is one"),
        ]
        for r, (label, cmd, help_) in enumerate(buttons):
            ttk.Button(steps, text=label, style='Step.TButton', command=cmd, width=22).grid(row=r, column=0, sticky='w', pady=1)
            self.label(steps, help_, soft=True).grid(row=r, column=1, sticky='w', padx=12)
        tk.Frame(self.game_tab, bg=BG, height=14).pack()

    def game_dir(self):
        return os.path.join(ROOT, 'games', self.s['name'])

    def need_name(self):
        if not re.fullmatch(r'[a-z0-9_]+', self.s['name'] or ''):
            messagebox.showwarning('Name', 'Enter a short name: lowercase, digits or _ (for example mygame).')
            return False
        return True

    def cmds_extract(self):
        if not os.path.isfile(self.s['dump']):
            raise RuntimeError('choose the decrypted dump first')
        return [('Extracting', [sys.executable, os.path.join(ROOT, 'tools', 'extract_game.py'), self.s['dump'], self.game_dir()])]

    def cmds_entries(self):
        return [('Finding entries', [sys.executable, os.path.join(ROOT, 'tools', 'find_entries.py'), self.game_dir(), '--write']),
                ('CRO module entries', [sys.executable, os.path.join(ROOT, 'tools', 'cro_entries.py'), self.game_dir()])]

    def cmds_build(self):
        names = {'switch': 'Switch', 'switch2': 'Switch 2'}
        backend = BACKENDS.get(self.s.get('backend'), 'gl')
        steps = []
        for t in TARGETS.get(self.s.get('target'), ['switch']):
            b = backend if t == 'switch' else 'gl'  # (the Switch 2 has no deko3d)
            steps.append((f'Building for {names[t]}' + (' (deko3d)' if b == 'deko3d' else ''),
                          [sys.executable, os.path.join(ROOT, 'tools', 'switch', 'build_switch.py'), self.game_dir(), '--work', self.s['work'],
                           '--sd', os.path.join(self.s['work'], 'sd'), '--target', t, '--backend', b]))
        return steps

    def step_extract(self):
        if self.need_name():
            self.run_steps(self.cmds_extract)

    def step_entries(self):
        if self.need_name():
            self.run_steps(self.cmds_entries)

    def step_build(self):
        if self.need_name():
            self.run_steps(self.cmds_build)

    def step_all(self):
        if not self.need_name():
            return
        first = [] if os.path.isfile(os.path.join(self.game_dir(), 'code.bin')) else [self.cmds_extract]
        self.run_steps(first + [self.cmds_entries, self.cmds_build], then=self.step_upload)

    def step_nsp(self):
        if not self.need_name():
            return
        miss = [n for n, k in (('hacBrewPack', 'hacbrewpack'), ('prod.keys', 'keys')) if not os.path.isfile(self.s[k])]
        if not os.path.isfile(os.path.join(self.s['hbloader'], 'source', 'main.c')):
            miss.append('nx-hbloader')
        if miss:
            messagebox.showwarning('NSP', 'Missing: ' + ', '.join(miss) + '. Get them in the Requirements tab.')
            return
        self.run_steps([('Making the NSP', [sys.executable, os.path.join(ROOT, 'tools', 'switch', 'make_forwarder.py'), self.game_dir(),
                                             '--keys', self.s['keys'], '--hbloader', self.s['hbloader'], '--hacbrewpack', self.s['hacbrewpack'],
                                             '--out', os.path.join(self.s['work'], 'nsp'), '--work', self.s['work']] +
                        (['--video-capture'] if messagebox.askyesno('NSP', "Let the console's capture button record video in this game?") else []))])

    # -- the console tab
    def build_console_tab(self):
        c = self.card(self.console_tab, None, "The console's FTP", 'ftpd or sys-ftpd open on it')
        row = tk.Frame(c, bg=CARD)
        row.pack(fill='x')
        self.label(row, 'IP').pack(side='left')
        ttk.Entry(row, textvariable=self.vars['ftp_host'], width=18).pack(side='left', padx=(8, 16))
        self.label(row, 'Port').pack(side='left')
        ttk.Entry(row, textvariable=self.vars['ftp_port'], width=8).pack(side='left', padx=(8, 16))
        ttk.Button(row, text='Test connection', style='Soft.TButton', command=lambda: self.background('FTP', self.test_ftp)).pack(side='left')
        ttk.Button(row, text='ftpd (page)', style='Text.TButton', command=lambda: webbrowser.open(LINKS['ftpd'])).pack(side='left', padx=6)

        c = self.card(self.console_tab, None, 'The game on the console', 'the one in the Game tab')
        row = tk.Frame(c, bg=CARD)
        row.pack(fill='x')
        ttk.Button(row, text="Read the game's log", style='Soft.TButton', command=lambda: self.background('log', self.read_log)).pack(side='left')
        self.label(row, '(sdmc:/3ds-nx/saves/<title id>/log.txt, the last 200 lines)', soft=True).pack(side='left', padx=12)
        row = tk.Frame(c, bg=CARD)
        row.pack(fill='x', pady=(8, 0))
        ttk.Button(row, text='Send to the console', style='Soft.TButton', command=self.step_upload).pack(side='left')
        self.label(row, "(the same as step 5: the NRO, the game's data and the NSP if there is one)", soft=True).pack(side='left', padx=12)
        row = tk.Frame(c, bg=CARD)
        row.pack(fill='x', pady=(8, 0))
        ttk.Button(row, text='Compile new shaders (deko3d)', style='Soft.TButton', command=self.step_dk_shaders).pack(side='left')
        self.label(row, "(the ones the game asked for and didn't have yet: fetched by FTP, compiled here and sent back; the next time the game "
                        'opens it uses them)', soft=True, wraplength=520, justify='left').pack(side='left', padx=12)
        tk.Frame(self.console_tab, bg=BG, height=14).pack()

    def step_dk_shaders(self):
        self.run_steps([('Compiling the new shaders', [sys.executable, os.path.join(ROOT, 'tools', 'switch', 'dk_shaders.py'), 'sync', '--ftp',
                                                           f"{self.s['ftp_host']}:{self.s['ftp_port']}"])])

    def ftp(self):
        ftp = ftplib.FTP()
        ftp.connect(self.s['ftp_host'], int(self.s['ftp_port']), timeout=15)
        ftp.login()
        return ftp

    def test_ftp(self):
        ftp = self.ftp()
        self.out('Connected: ' + ', '.join(ftp.nlst('/')[:8]) + '\n')
        ftp.quit()

    def read_log(self):
        with open(os.path.join(self.game_dir(), 'info.json'), encoding='utf-8') as f:
            tid = json.load(f)['program_id'].lower().removeprefix('0x').rjust(16, '0')
        buf = io.BytesIO()
        ftp = self.ftp()
        ftp.retrbinary(f'RETR /3ds-nx/saves/{tid}/log.txt', buf.write)
        ftp.quit()
        lines = buf.getvalue().decode('utf-8', 'replace').splitlines()
        self.out('\n'.join(lines[-200:]) + '\n')

    def step_upload(self):
        if self.need_name():
            self.background('Sending', self.upload)

    def upload(self):
        name, sd = self.s['name'], os.path.join(self.s['work'], 'sd')
        files = []
        for base in ('switch', '3ds-nx'):
            for dirpath, _dirs, names in os.walk(os.path.join(sd, base)):
                for n in names:
                    p = os.path.join(dirpath, n)
                    rel = os.path.relpath(p, sd).replace('\\', '/')
                    if rel.startswith('switch/3ds-nx/') and n not in (f'{name}.nro', f'{name}-switch2.nro', f'{name}-dk.nro'):
                        continue  # only this game's NRO
                    if rel.startswith('3ds-nx/games/') and not rel.startswith(f'3ds-nx/games/{name}/'):
                        continue
                    files.append((p, '/' + rel))
        nsp_dir = os.path.join(self.s['work'], 'nsp')
        if os.path.isdir(nsp_dir):
            files += [(os.path.join(nsp_dir, n), f'/3ds-nx/nsp/{name}.nsp') for n in os.listdir(nsp_dir) if n.startswith(name + ' [')]
        if not files:
            raise RuntimeError('nothing to send: build the NRO first (step 3)')
        ftp = self.ftp()
        ftp.voidcmd('TYPE I')
        made = set()
        for local, remote in files:
            d = remote.rsplit('/', 1)[0]
            parts = d.strip('/').split('/')
            for i in range(1, len(parts) + 1):
                sub = '/' + '/'.join(parts[:i])
                if sub not in made:
                    try:
                        ftp.mkd(sub)
                    except ftplib.error_perm:
                        pass
                    made.add(sub)
            size = os.path.getsize(local)
            try:
                if ftp.size(remote) == size and not remote.endswith('.nro'):
                    self.out(f'already there: {remote}\n')
                    continue
            except ftplib.error_perm:
                pass
            sent = [0]

            def progress(b, remote=remote, size=size):
                sent[0] += len(b)
                self.q.put(('status', f'{remote}: {sent[0] * 100 // max(1, size)}%'))

            with open(local, 'rb') as fh:
                ftp.storbinary('STOR ' + remote, fh, blocksize=1 << 16, callback=progress)
            ok = ftp.size(remote) == size
            self.out(f'{"sent" if ok else "SIZE MISMATCH!"}: {remote} ({size >> 10} KB)\n')
        ftp.quit()
        self.q.put(('status', ''))
        self.out('Done. On the console: Homebrew Menu (open a game holding R) or the installed NSP.\n')

    # -- running things
    def out(self, text):
        self.q.put(('out', text))

    def background(self, what, fn):
        if self.busy:
            messagebox.showinfo('Busy', 'Wait for the running task to finish.')
            return
        self.begin(what)

        def run():
            ok = True
            try:
                fn()
            except Exception as e:  # shown, not raised: the window stays
                self.out(f'{what}: {e}\n')
                ok = False
            finally:
                self.q.put(('done', None, ok))

        threading.Thread(target=run, daemon=True).start()

    def run_steps(self, steps, then=None):
        """steps: (title, argv) pairs, or functions returning such lists (evaluated as they're reached); stops at the first failure"""
        if self.busy:
            messagebox.showinfo('Busy', 'Wait for the running task to finish.')
            return
        if callable(steps):
            steps = [steps]
        self.begin('')
        env = dict(os.environ, DEVKITPRO=self.s['devkitpro'], RECOMP_CRO_BASE='0x1C000000', PYTHONUNBUFFERED='1')

        def run():
            ok = True
            try:
                todo = []
                for s in steps:
                    todo += s() if callable(s) else [s]
                self.q.put(('steps', [title for title, _argv in todo]))
                for i, (title, argv) in enumerate(todo, 1):
                    self.out(f'\n=== {title}\n')
                    self.q.put(('step', i, title))
                    p = subprocess.Popen(argv, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace',
                                         creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)
                    for line in p.stdout:
                        self.out(line)
                    if p.wait():
                        self.out(f'*** {title}: ended with an error ({p.returncode})\n')
                        ok = False
                        break
            except Exception as e:
                self.out(f'*** {e}\n')
                ok = False
            finally:
                self.q.put(('done', then if ok else None, ok))

        threading.Thread(target=run, daemon=True).start()

    def pump(self):
        try:
            while True:
                kind, *rest = self.q.get_nowait()
                if kind == 'out':
                    self.say(rest[0])
                elif kind == 'status':
                    self.progress(rest[0])
                elif kind == 'steps':
                    self.step_names = rest[0]
                elif kind == 'step':
                    self.step_i, self.doing = rest
                    self.draw_steps(self.step_names, self.step_i)
                    self.headline.configure(text=self.doing + '…')
                    self.progress('')
                elif kind == 'set':
                    self.vars[rest[0]].set(rest[1])
                    self.refresh_requirements()
                elif kind == 'done':
                    self.busy = False
                    self.refresh_requirements()
                    self.finish(rest[1], rest[0])
                    if rest[0]:
                        rest[0]()
        except queue.Empty:
            pass
        self.after(100, self.pump)


if __name__ == '__main__':
    App().mainloop()
