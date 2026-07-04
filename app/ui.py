from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from tkinter import BOTH, END, BooleanVar, StringVar, Tk, filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from app import get_app_title
from app.ilspy import AppState, LANGUAGES, build_command, detect_tool, find_option, format_command, load_help
from app.worker import cancel_process, install_or_update_ilspy, run_process

APP_NAME = get_app_title()


class App:
    def __init__(self, root: Tk) -> None:
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1600x760")
        self.root.minsize(1600, 720)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.process: subprocess.Popen[str] | None = None
        self.worker: threading.Thread | None = None
        self.help_text = ""
        self.help_tool = ""
        self.assembly = StringVar()
        self.output = StringVar()
        self.references = StringVar()
        self.tool = StringVar()
        self.mode = StringVar(value="Проект C#")
        self.language = StringVar(value="Latest")
        self.nested = BooleanVar(value=True)
        self.use_pdb = BooleanVar(value=True)
        self.baml = BooleanVar(value=True)
        self.dead_code = BooleanVar()
        self.dead_stores = BooleanVar()
        self.preview = StringVar()
        self.status = StringVar(value="Готово")
        self._build_ui()
        self._detect_tool()
        self._refresh_capabilities()
        self._bind_preview()
        self._update_preview()
        self.root.after(100, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _state(self) -> AppState:
        return AppState(
            assembly=self.assembly.get(),
            output=self.output.get(),
            references=self.references.get(),
            tool=self.tool.get(),
            mode=self.mode.get(),
            language=self.language.get(),
            nested=self.nested.get(),
            use_pdb=self.use_pdb.get(),
            baml=self.baml.get(),
            dead_code=self.dead_code.get(),
            dead_stores=self.dead_stores.get(),
        )

    def _build_ui(self) -> None:
        frame = ttk.Frame(self.root, padding=12)
        frame.pack(fill=BOTH, expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(7, weight=1)
        self._path_row(frame, 0, "Сборка DLL/EXE:", self.assembly, self._choose_assembly)
        self._path_row(frame, 1, "Каталог результата:", self.output, self._choose_output)
        self._path_row(frame, 2, "Каталог зависимостей:", self.references, self._choose_references)
        self._path_row(frame, 3, "Исполняемый файл ilspycmd:", self.tool, self._choose_tool)

        options = ttk.LabelFrame(frame, text="Параметры", padding=10)
        options.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 8))
        for column in range(2):
            options.columnconfigure(column, weight=1)

        ttk.Label(options, text="Режим:").grid(row=0, column=0, sticky="w")
        ttk.Combobox(options, textvariable=self.mode, values=["Проект C#", "Один файл C#", "IL-код"], state="readonly").grid(
            row=1, column=0, sticky="ew", padx=(0, 8), pady=(0, 8)
        )
        ttk.Label(options, text="Версия языка C#:").grid(row=0, column=1, sticky="w")
        self.language_box = ttk.Combobox(options, textvariable=self.language, values=LANGUAGES, state="readonly")
        self.language_box.grid(row=1, column=1, sticky="ew", pady=(0, 8))

        self.nested_check = ttk.Checkbutton(
            options, text="Вложенные каталоги пространств имён", variable=self.nested
        )
        self.nested_check.grid(row=2, column=0, sticky="ew", padx=(0, 8), pady=(4, 0))
        self.pdb_check = ttk.Checkbutton(
            options, text="Использовать имена из PDB", variable=self.use_pdb
        )
        self.pdb_check.grid(row=2, column=1, sticky="ew", pady=(4, 0))
        self.baml_check = ttk.Checkbutton(
            options, text="Преобразовать BAML в XAML", variable=self.baml
        )
        self.baml_check.grid(row=3, column=0, sticky="ew", padx=(0, 8), pady=(4, 0))
        self.dead_code_check = ttk.Checkbutton(
            options, text="Удалить недостижимый код", variable=self.dead_code
        )
        self.dead_code_check.grid(row=3, column=1, sticky="ew", pady=(4, 0))
        self.dead_stores_check = ttk.Checkbutton(
            options, text="Удалить лишние присваивания", variable=self.dead_stores
        )
        self.dead_stores_check.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        self.optional_controls = [
            (self.nested_check, self.nested, ("--nested-directories",)),
            (self.pdb_check, self.use_pdb, ("-usepdb", "--use-varnames-from-pdb")),
            (self.baml_check, self.baml, ("--decompile-baml",)),
            (self.dead_code_check, self.dead_code, ("--no-dead-code",)),
            (self.dead_stores_check, self.dead_stores, ("--no-dead-stores",)),
        ]

        ttk.Label(frame, text="Команда:").grid(row=5, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.preview, state="readonly").grid(
            row=5, column=1, columnspan=2, sticky="ew", pady=4
        )

        controls = ttk.Frame(frame)
        controls.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(4, 8))
        for column in range(3):
            controls.columnconfigure(column, weight=1)
        self.run_button = ttk.Button(controls, text="Декомпилировать", command=self._start)
        self.run_button.grid(row=0, column=0, sticky="ew")
        self.cancel_button = ttk.Button(
            controls, text="Отменить", command=self._cancel, state="disabled"
        )
        self.cancel_button.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(controls, text="Проверить ILSpy", command=self._check).grid(row=0, column=2, sticky="ew")
        ttk.Button(controls, text="Установить или обновить", command=self._install).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0), padx=(0, 6)
        )
        ttk.Button(controls, text="Открыть результат", command=self._open_output).grid(
            row=1, column=2, sticky="ew", pady=(6, 0)
        )

        log_box = ttk.LabelFrame(frame, text="Журнал", padding=6)
        log_box.grid(row=7, column=0, columnspan=3, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.log = ScrolledText(log_box, wrap="word", height=16, state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")

        bottom = ttk.Frame(frame)
        bottom.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        bottom.columnconfigure(0, weight=1)
        ttk.Label(bottom, textvariable=self.status).grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=180)
        self.progress.grid(row=0, column=1, sticky="e")

    def _path_row(self, parent, row: int, label: str, variable: StringVar, command) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=8, pady=3)
        ttk.Button(parent, text="Обзор…", command=command).grid(row=row, column=2, sticky="e", pady=3)

    def _bind_preview(self) -> None:
        variables = (
            self.assembly,
            self.output,
            self.references,
            self.tool,
            self.mode,
            self.language,
            self.nested,
            self.use_pdb,
            self.baml,
            self.dead_code,
            self.dead_stores,
        )
        for variable in variables:
            variable.trace_add("write", lambda *_: self._update_preview())

    def _choose_assembly(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите сборку .NET",
            filetypes=[("Сборки .NET", "*.dll *.exe"), ("Все файлы", "*")],
        )
        if path:
            self.assembly.set(path)
            if not self.output.get():
                source = Path(path)
                self.output.set(str(Path("output") / source.stem))

    def _choose_output(self) -> None:
        if path := filedialog.askdirectory(title="Каталог результата"):
            self.output.set(path)

    def _choose_references(self) -> None:
        if path := filedialog.askdirectory(title="Каталог зависимостей"):
            self.references.set(path)

    def _choose_tool(self) -> None:
        if path := filedialog.askopenfilename(title="Выберите ilspycmd"):
            self.tool.set(path)
            self._refresh_capabilities(force=True)

    def _detect_tool(self) -> str | None:
        tool = detect_tool(self.tool.get())
        if tool and self.tool.get() != tool:
            self.tool.set(tool)
        return tool

    def _find_option(self, *names: str) -> str | None:
        return find_option(self.help_text, *names)

    def _refresh_capabilities(self, force: bool = False) -> None:
        tool = self._detect_tool()
        if not tool:
            self.help_text = ""
            self.help_tool = ""
        elif force or tool != self.help_tool:
            self.help_text = load_help(tool)
            self.help_tool = tool

        for widget, variable, aliases in self.optional_controls:
            supported = bool(self._find_option(*aliases))
            widget.configure(state="normal" if supported else "disabled")
            if not supported:
                variable.set(False)

        self.baml_check.configure(
            text="Преобразовать BAML в XAML"
            if self._find_option("--decompile-baml")
            else "Преобразовать BAML в XAML (не поддерживается версией ILSpy)"
        )
        self.language_box.configure(
            state="readonly" if self._find_option("-lv", "--languageversion") else "disabled"
        )

    def _command(self, validate: bool = True) -> list[str]:
        return build_command(self._state(), self.help_text, validate=validate)

    def _format(self, command: list[str]) -> str:
        return format_command(command)

    def _update_preview(self) -> None:
        try:
            self.preview.set(self._format(self._command(False)))
        except Exception:
            self.preview.set("")

    def _start(self) -> None:
        self._refresh_capabilities()
        try:
            command = self._command()
            Path(self.output.get()).expanduser().mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError) as error:
            messagebox.showerror(APP_NAME, str(error))
            return
        self._append("\n$ " + self._format(command) + "\n")
        self._start_worker(lambda: self._run_process(command), "Декомпиляция завершена.")

    def _check(self) -> None:
        if not (tool := self._detect_tool()):
            messagebox.showerror(APP_NAME, "ilspycmd не найден.")
            return
        command = [tool, "--version"]
        self._append("\n$ " + self._format(command) + "\n")
        self._start_worker(lambda: self._run_process(command), "ILSpy доступен.")

    def _install(self) -> None:
        if not shutil.which("dotnet"):
            messagebox.showerror(APP_NAME, "Команда dotnet не найдена. Сначала установите .NET SDK.")
            return
        self._start_worker(
            lambda: install_or_update_ilspy(
                self._format,
                lambda message: self.events.put(("log", message)),
                self._run_process,
            ),
            "ilspycmd установлен или обновлён.",
        )

    def _start_worker(self, operation, success: str) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showwarning(APP_NAME, "Другая операция уже выполняется.")
            return
        self.run_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.progress.start(12)
        self.status.set("Выполняется…")

        def target() -> None:
            try:
                self.events.put(("finished", (operation(), success)))
            except Exception as error:
                self.events.put(("error", str(error)))

        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    def _run_process(self, command: list[str]) -> int:
        return run_process(
            command,
            lambda line: self.events.put(("log", line)),
            self._set_process,
        )

    def _set_process(self, process: subprocess.Popen[str] | None) -> None:
        self.process = process

    def _cancel(self) -> None:
        if not self.process or self.process.poll() is not None:
            return
        self.status.set("Отмена…")
        cancel_process(self.process)

    def _poll(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "log":
                    self._append(str(payload))
                elif event == "finished":
                    code, success = payload
                    self._finish(int(code), str(success))
                elif event == "error":
                    self._finish(-1, "")
                    messagebox.showerror(APP_NAME, str(payload))
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _finish(self, code: int, success: str) -> None:
        self.progress.stop()
        self.run_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        if code == 0:
            if success != "Декомпиляция завершена.":
                self._refresh_capabilities(force=True)
            self.status.set(success)
            self._append(success + "\n")
        else:
            description = f"сигнал {-code}" if code < 0 else f"код {code}"
            self.status.set(f"Ошибка: {description}")
            self._append(f"Процесс завершился: {description}.\n")

    def _append(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert(END, text)
        self.log.see(END)
        self.log.configure(state="disabled")

    def _open_output(self) -> None:
        path = Path(self.output.get().strip()).expanduser()
        if not path.is_dir():
            messagebox.showerror(APP_NAME, "Каталог результата ещё не создан.")
            return
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])

    def _close(self) -> None:
        self._cancel()
        self.root.destroy()
