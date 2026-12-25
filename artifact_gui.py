"""Optional local desktop interface. Uses Tk, never contacts a service."""
from __future__ import annotations

import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from manifest_check import check_manifest, load_manifest, snapshot_to_file, VERSION

LABELS = {
    "en": {
        "title": "Artifact Manifest Check", "folder": "1. Folder to check", "browse": "Browse...",
        "manifest": "2. Manifest file", "open": "Open...", "save": "Save as...",
        "snapshot": "Create snapshot", "check": "Check folder", "strict": "Check unlisted files (v1)",
        "hint": "Choose a folder. Save its snapshot outside that folder. Later, open the snapshot and check the folder.",
        "ready": "Ready", "working": "Working...", "done": "Snapshot created: {count} files",
        "match": "All checked files match.", "diff": "Differences or errors found.",
        "unchanged": "Unchanged", "changed": "Changed", "missing": "Missing",
        "added": "Added", "error": "Error", "select": "Choose both the folder and manifest file.",
        "outside": "Save the snapshot outside the checked folder.",
        "failed": "Operation failed", "busy": "Please wait for the current operation to finish.",
        "limited": "Unlisted files were not checked.", "language": "Language",
    },
    "ja": {
        "title": "ファイル整合性チェック", "folder": "1. 確認するフォルダ", "browse": "選択...",
        "manifest": "2. 確認用マニフェスト", "open": "開く...", "save": "保存先...",
        "snapshot": "基準を作成", "check": "フォルダを確認", "strict": "未登録ファイルも確認（v1）",
        "hint": "フォルダを選び、基準ファイルをその外に保存します。後から基準を開いて、変更や欠損を確認できます。",
        "ready": "準備完了", "working": "処理中...", "done": "基準を作成しました：{count}ファイル",
        "match": "確認したファイルはすべて一致しています。", "diff": "変更・欠損・追加・エラーが見つかりました。",
        "unchanged": "一致", "changed": "変更", "missing": "欠損",
        "added": "追加", "error": "エラー", "select": "フォルダとマニフェストを選んでください。",
        "outside": "基準ファイルは確認対象フォルダの外に保存してください。",
        "failed": "処理できませんでした", "busy": "現在の処理が終わるまでお待ちください。",
        "limited": "未登録ファイルは確認していません。", "language": "言語",
    },
}


def localized_report(report: dict, language: str) -> str:
    words = LABELS[language]
    lines = [words["match"] if report["ok"] else words["diff"], ""]
    for item in report["files"]:
        if item["status"] != "unchanged":
            name = json.dumps(item["path"], ensure_ascii=False).encode(
                "utf8", "backslashreplace").decode("utf8")
            lines.append(f'{words[item["status"]]}: {name}')
    lines += ["", " / ".join(f"{words[key]}: {n}" for key, n in report["summary"].items())]
    if not report["extra_files_checked"]:
        lines.append(words["limited"])
    return "\n".join(lines)


class App:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        self.root, self.tk, self.ttk = root, tk, ttk
        self.dialog, self.messages = filedialog, messagebox
        self.folder = tk.StringVar()
        self.manifest = tk.StringVar()
        self.lang = tk.StringVar(value="English")
        self.strict = tk.BooleanVar(value=False)
        self.status = tk.StringVar()
        self.queue = Queue()
        self.busy = False
        self.last_report = None
        root.minsize(620, 390)
        root.geometry("800x540")
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(7, weight=1)
        header = ttk.Frame(frame)
        header.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 12))
        self.title = ttk.Label(header, font=("TkDefaultFont", 16, "bold"))
        self.title.pack(side="left")
        picker = ttk.Combobox(header, state="readonly", textvariable=self.lang,
                              values=("English", "日本語"), width=10)
        picker.pack(side="right")
        picker.bind("<<ComboboxSelected>>", lambda _: self.relabel())
        self.folder_label = ttk.Label(frame)
        self.folder_label.grid(row=1, column=0, sticky="w")
        self.folder_entry = ttk.Entry(frame, textvariable=self.folder)
        self.folder_entry.grid(row=2, column=0, sticky="ew", padx=(0, 8), pady=(4, 12))
        self.folder_button = ttk.Button(frame, command=self.choose_folder)
        self.folder_button.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(4, 12))
        self.manifest_label = ttk.Label(frame)
        self.manifest_label.grid(row=3, column=0, sticky="w")
        self.manifest_entry = ttk.Entry(frame, textvariable=self.manifest)
        self.manifest_entry.grid(row=4, column=0, sticky="ew", padx=(0, 8), pady=(4, 12))
        self.open_button = ttk.Button(frame, command=self.choose_manifest)
        self.open_button.grid(row=4, column=1, padx=(0, 6), pady=(4, 12))
        self.save_button = ttk.Button(frame, command=self.choose_output)
        self.save_button.grid(row=4, column=2, pady=(4, 12))
        controls = ttk.Frame(frame)
        controls.grid(row=5, column=0, columnspan=3, sticky="ew")
        self.snapshot_button = ttk.Button(controls, command=lambda: self.run("snapshot"))
        self.snapshot_button.pack(side="left", padx=(0, 8))
        self.check_button = ttk.Button(controls, command=lambda: self.run("check"))
        self.check_button.pack(side="left", padx=(0, 8))
        self.strict_box = ttk.Checkbutton(controls, variable=self.strict)
        self.strict_box.pack(side="left")
        self.hint = ttk.Label(frame, wraplength=700, justify="left")
        self.hint.grid(row=6, column=0, columnspan=3, sticky="ew", pady=12)
        body = ttk.Frame(frame)
        body.grid(row=7, column=0, columnspan=3, sticky="nsew")
        body.rowconfigure(0, weight=1); body.columnconfigure(0, weight=1)
        self.result = tk.Text(body, wrap="word", height=8, state="disabled")
        self.result.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(body, command=self.result.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.result.configure(yscrollcommand=scroll.set)
        ttk.Label(frame, textvariable=self.status).grid(row=8, column=0, columnspan=3,
                                                       sticky="w", pady=(10, 0))
        self.controls = (self.folder_entry, self.manifest_entry, self.folder_button,
                         self.open_button, self.save_button, self.snapshot_button,
                         self.check_button, self.strict_box)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.relabel()
        root.after(60, self.poll)

    @property
    def language(self):
        return "ja" if self.lang.get() == "日本語" else "en"

    @property
    def words(self):
        return LABELS[self.language]

    def relabel(self):
        w = self.words
        self.root.title(f'{w["title"]} {VERSION}')
        for widget, key in ((self.title, "title"), (self.folder_label, "folder"),
                            (self.folder_button, "browse"), (self.manifest_label, "manifest"),
                            (self.open_button, "open"), (self.save_button, "save"),
                            (self.snapshot_button, "snapshot"), (self.check_button, "check"),
                            (self.strict_box, "strict"), (self.hint, "hint")):
            widget.configure(text=w[key])
        self.status.set(w["working"] if self.busy else w["ready"])
        if self.last_report is not None:
            self.show(localized_report(self.last_report, self.language))

    def show(self, text):
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.insert("1.0", text)
        self.result.configure(state="disabled")

    def choose_folder(self):
        result = self.dialog.askdirectory(parent=self.root)
        if result:
            self.folder.set(result)

    def choose_manifest(self):
        result = self.dialog.askopenfilename(parent=self.root,
                                              filetypes=[("JSON", "*.json"), ("All files", "*")])
        if result:
            self.manifest.set(result)

    def choose_output(self):
        folder = Path(self.folder.get()).expanduser() if self.folder.get() else Path.home()
        result = self.dialog.asksaveasfilename(parent=self.root, initialdir=str(folder.parent),
                                                initialfile=folder.name + "-manifest.json",
                                                defaultextension=".json",
                                                filetypes=[("JSON", "*.json")])
        if result:
            self.manifest.set(result)

    def run(self, action):
        if self.busy:
            return
        if not self.folder.get().strip() or not self.manifest.get().strip():
            self.status.set(self.words["select"])
            return
        folder, manifest = Path(self.folder.get()).expanduser(), Path(self.manifest.get()).expanduser()
        strict = self.strict.get()
        self.busy = True
        self.last_report = None
        self.status.set(self.words["working"])
        self.show("")
        for control in self.controls:
            control.configure(state="disabled")

        def work():
            try:
                if action == "snapshot":
                    self.queue.put(("snapshot", snapshot_to_file(folder, manifest)))
                else:
                    self.queue.put(("check", check_manifest(folder, load_manifest(manifest), strict=strict)))
            except (OSError, ValueError, RuntimeError, RecursionError) as exc:
                self.queue.put(("error", f"{type(exc).__name__}: {exc}"))
        Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            action, value = self.queue.get_nowait()
        except Empty:
            self.root.after(60, self.poll)
            return
        self.busy = False
        for control in self.controls:
            control.configure(state="normal")
        if action == "snapshot":
            self.status.set(self.words["done"].format(count=value))
            self.show(self.status.get())
        elif action == "check":
            self.last_report = value
            self.show(localized_report(value, self.language))
            self.status.set(self.words["match"] if value["ok"] else self.words["diff"])
        else:
            self.status.set(self.words["failed"])
            self.show(str(value).encode("utf8", "backslashreplace").decode("utf8"))
        self.root.after(60, self.poll)

    def close(self):
        if self.busy:
            self.status.set(self.words["busy"])
        else:
            self.root.destroy()


def main() -> int:
    import sys
    try:
        import tkinter as tk
    except ImportError:
        print("Tkinter is unavailable. Install your platform's Python Tk support or use the CLI.", file=sys.stderr)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"Desktop GUI unavailable: {exc}", file=sys.stderr)
        return 1
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
