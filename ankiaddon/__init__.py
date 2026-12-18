from enum import Enum
import json
import pathlib
import shlex
import shutil
import subprocess
import sys
from typing import List, Optional, TypedDict, Union

from aqt import mw
import aqt.qt as qt
from aqt.utils import showInfo

from .detect_backend import check_backend

IS_WINDOWS = sys.platform == "win32"

ADDON_DIR = str(pathlib.Path(__file__).parent.resolve())
BACKEND_PATH: Optional[str] = None


def get_python_path() -> str:
    if IS_WINDOWS:
        for candidate in ("python", "py"):
            found = shutil.which(candidate)
            if found:
                return found
        return sys.executable

    for candidate in ("python3", "python"):
        found = shutil.which(candidate)
        if found:
            return found
    return sys.executable


class ConfigKeySource(Enum):
    DEFAULT = 0
    CLI = 1
    CONFIG_FILE = 2


def resolve_key_source(i: int) -> str:
    if i == ConfigKeySource.DEFAULT.value:
        return "default"
    elif i == ConfigKeySource.CLI.value:
        return "cli"
    elif i == ConfigKeySource.CONFIG_FILE.value:
        return "config_file"
    else:
        raise ValueError(f"Unknown key source: {i}")


class Option(TypedDict):
    id: str
    source: int
    cli_name: str
    help: str
    type: str
    value: Union[str, int, bool, List[str]]


class Config(TypedDict):
    options: List[Option]
    options_clis: dict[str, str]


def _resolve_backend_executable() -> str:
    if not BACKEND_PATH:
        raise ValueError("BACKEND_PATH is not set")
    return shutil.which(BACKEND_PATH) or BACKEND_PATH


def convert_to_user_cli_command(params: list[str]) -> str:
    if not BACKEND_PATH:
        raise ValueError("BACKEND_PATH is not set")
    argv = [BACKEND_PATH, *params]
    if IS_WINDOWS:
        return subprocess.list2cmdline(argv)
    return " ".join(shlex.quote(arg) for arg in argv)


def _background_subprocess_kwargs(capture: bool) -> dict:
    kwargs: dict = {"cwd": ADDON_DIR}
    if capture:
        kwargs.update(capture_output=True, text=True)
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kwargs


def call_typ2anki_cli(params: list[str], showUser: bool):
    backend = _resolve_backend_executable()
    command = [backend, *params]
    if showUser:
        if IS_WINDOWS:
            return subprocess.run(
                ["cmd.exe", "/c", subprocess.list2cmdline(command)],
                cwd=ADDON_DIR,
            )
        return subprocess.run(command, shell=True, cwd=ADDON_DIR)
    return subprocess.run(
        command, **_background_subprocess_kwargs(capture=True)
    )


def detect_terminal() -> Optional[list[str]]:
    if IS_WINDOWS:
        for exe in ("wt.exe", "cmd.exe"):
            found = shutil.which(exe)
            if found:
                return [found]
        return None

    terminals = [
        ["wezterm", "start", "--"],
        ["alacritty", "-e"],
        ["kitty", "-e"],
        ["gnome-terminal", "--maximize", "--"],
        ["konsole", "-e"],
        ["xterm", "-e"],
        ["terminator", "-e"],
        ["xfce4-terminal", "--command"],
        ["lxterminal", "-e"],
        ["terminology", "-e"],
        ["tilix", "-e"],
        ["foot", "-e"],
        ["urxvt", "-e"],
    ]
    for term in terminals:
        if shutil.which(term[0]):
            return term
    return None


def _launch_in_terminal(
    terminal: list[str], argv: list[str], keep_open: bool = True
) -> None:
    if IS_WINDOWS:
        term_exe = terminal[0].lower()
        cmdline = subprocess.list2cmdline(argv)
        if term_exe.endswith("wt.exe"):
            # Windows Terminal subcommand syntax differs from POSIX -e flags.
            subprocess.Popen(
                [
                    terminal[0],
                    "new-tab",
                    "cmd.exe",
                    "/k" if keep_open else "/c",
                    cmdline,
                ]
            )
        else:
            flag = "/k" if keep_open else "/c"
            subprocess.Popen([terminal[0], flag, cmdline])
        return

    subprocess.Popen(terminal + argv)


def openBackendSetup() -> None:
    global BACKEND_PATH
    backend = check_backend(download=False)
    err = None
    fatal_error = False
    if isinstance(backend, tuple):
        backend_path, error = backend
        if backend_path:
            BACKEND_PATH = backend_path
        else:
            fatal_error = True
        if error:
            err = error
    elif backend:
        BACKEND_PATH = backend
    else:
        fatal_error = True
        err = "Unknown error detecting backend."

    if not err:
        openFileChoser()
        return

    dialog = qt.QDialog(mw)
    mw.objBackendDialog = dialog  # type: ignore
    dialog.setWindowTitle("typ2anki: Backend Setup")
    layout = qt.QVBoxLayout(dialog)

    label = qt.QLabel()
    label.setWordWrap(True)
    extra_note = (
        "\n\nAutomatic backend setup is disabled on Windows; install or configure typ2anki manually."
        if IS_WINDOWS
        else ""
    )
    if fatal_error:
        label.setText(
            "A fatal error occurred while detecting the typ2anki backend:\n"
            + str(err)
            + extra_note
        )
    else:
        label.setText(
            "An error occurred while detecting the typ2anki backend:\n"
            + str(err)
            + "\n\nYou can try to set up the backend again, or ignore this error and choose a file or folder to compile."
            + extra_note
        )
    layout.addWidget(label)

    install_button = qt.QPushButton("Set up/update Backend")
    install_button.setEnabled(not IS_WINDOWS)
    if IS_WINDOWS:
        install_button.setToolTip("Disabled on Windows")
    layout.addWidget(install_button)

    if not fatal_error:
        skip_button = qt.QPushButton("Ignore error")
        layout.addWidget(skip_button)

        def skip_backend_setup():
            try:
                mw.objBackendDialog.close()  # type: ignore
            except Exception:
                pass
            openFileChoser()

        skip_button.clicked.connect(skip_backend_setup)

    def setup_backend():
        if IS_WINDOWS:
            showInfo("Automatic backend setup is disabled on Windows.")
            return
        script_path = str(pathlib.Path(ADDON_DIR) / "detect_backend.py")
        terminal = detect_terminal()
        if terminal:
            _launch_in_terminal(
                terminal, [get_python_path(), script_path], keep_open=True
            )
        else:
            showInfo(
                f"No terminal emulator found. Please run {script_path} manually."
            )

    install_button.clicked.connect(setup_backend)

    dialog.setLayout(layout)
    dialog.show()


def openFileChoser() -> None:
    try:
        mw.objFileDialog.close()  # type: ignore
    except Exception:
        pass
    dialog = qt.QDialog(mw)
    mw.objFileDialog = dialog  # type: ignore
    dialog.setWindowTitle("typ2anki: Choose File or Folder")

    layout = qt.QVBoxLayout(dialog)

    file_button = qt.QPushButton("Choose File")
    folder_button = qt.QPushButton("Choose Folder")

    def choose_file():
        file_path, _ = qt.QFileDialog.getOpenFileName(
            dialog, "Select a file", "", "Zip Files (*.zip)"
        )
        if file_path:
            onChosenFile(file_path)

    def choose_folder():
        folder_path = qt.QFileDialog.getExistingDirectory(
            dialog, "Select a folder"
        )
        if folder_path:
            onChosenFile(folder_path)

    file_button.clicked.connect(choose_file)
    folder_button.clicked.connect(choose_folder)

    layout.addWidget(file_button)
    layout.addWidget(folder_button)
    dialog.setLayout(layout)
    dialog.show()


def onChosenFile(file_path: str) -> None:
    try:
        mw.objFileDialog.close()  # type: ignore
    except Exception:
        pass
    r = call_typ2anki_cli(["--print-config", file_path], False)
    if r:
        if r.returncode == 0:
            try:
                config: Config = json.loads(r.stdout)
                config["options_clis"] = {}
                for option in config["options"]:
                    if option["cli_name"]:
                        config["options_clis"][option["id"]] = option[
                            "cli_name"
                        ]
                show_config_dialog(config, file_path)
            except json.JSONDecodeError as e:
                showInfo(f"Failed to decode JSON: {e}\nRaw output: {r.stdout}")
        else:
            showInfo(f"Error loading configuration: {r.stdout}\n{r.stderr}")
    else:
        showInfo("No configuration found or an error occurred.")


def show_config_dialog(config: "Config", file_path: str):
    dialog = qt.QDialog(mw)
    dialog.setWindowTitle("typ2anki: Configuration Overrides")
    layout = qt.QFormLayout(dialog)

    description_label = qt.QLabel("Edit the compilation configuration")
    layout.addRow(description_label)

    header_layout = qt.QHBoxLayout()
    header_label = qt.QLabel("Override setting")
    header_layout.addWidget(header_label)
    header_layout.addStretch(1)
    layout.addRow("", header_layout)

    widgets = {}

    command_text_edit = qt.QTextEdit()
    command_text_edit.setReadOnly(True)

    def add_separator():
        line = qt.QLabel("-" * 150)
        layout.addRow(line)

    def generate_command_params():
        overrides = {}
        for option_id, widget_data in widgets.items():
            checkbox = widget_data["checkbox"]
            widget = widget_data["widget"]
            option_type = widget_data["type"]

            if checkbox.isChecked():
                if option_type == "str":
                    overrides[option_id] = widget.text()
                elif option_type == "int":
                    overrides[option_id] = widget.value()
                elif option_type == "store_true":
                    overrides[option_id] = widget.isChecked()
                elif option_type == "append":
                    overrides[option_id] = (
                        widget.text().split(",")
                        if isinstance(widget, qt.QLineEdit)
                        else widget.text()
                    )
                else:
                    overrides[option_id] = widget.text()

        params = []
        for option_id, value in overrides.items():
            cli_name = config["options_clis"].get(option_id)
            if cli_name:
                if isinstance(value, bool):
                    if value:
                        params.append(cli_name)
                elif isinstance(value, list):
                    for v in value:
                        params.append(cli_name)
                        params.append(str(v).strip())
                else:
                    params.append(cli_name)
                    params.append(str(value))
            else:
                print(f"cli_name not found for {option_id}")

        params.append(file_path)
        return params

    def generate_command():
        return convert_to_user_cli_command(generate_command_params())

    def update_command_text():
        command = generate_command()
        command_text_edit.setText(command)

    for option in config["options"]:
        option_id = option["id"]
        option_type = option["type"]
        option_value = option["value"]
        option_source = option["source"]

        override_checkbox = qt.QCheckBox()
        override_checkbox.setChecked(False)

        if option_type == "str":
            input_widget = qt.QLineEdit(str(option_value))
        elif option_type == "int":
            input_widget = qt.QSpinBox()
            input_widget.setValue(int(option_value))  # type: ignore
        elif option_type == "store_true":
            input_widget = qt.QCheckBox()
            input_widget.setChecked(bool(option_value))
        elif option_type == "append":
            input_widget = qt.QLineEdit(
                ",".join(option_value)
                if isinstance(option_value, list)
                else str(option_value)
            )
        else:
            input_widget = qt.QLineEdit(str(option_value))

        input_widget.setEnabled(False)

        def toggle_widget(checkbox, widget):
            widget.setEnabled(checkbox.isChecked())
            update_command_text()

        override_checkbox.stateChanged.connect(
            lambda state, w=input_widget, c=override_checkbox: toggle_widget(
                c, w
            )
        )

        if isinstance(input_widget, qt.QSpinBox):
            input_widget.valueChanged.connect(update_command_text)
        elif isinstance(input_widget, qt.QCheckBox):
            input_widget.stateChanged.connect(update_command_text)
        elif isinstance(input_widget, qt.QLineEdit):
            input_widget.textChanged.connect(update_command_text)

        input_widget.setToolTip(option["help"])

        label = f"{option_id} ({resolve_key_source(option_source)})"
        hbox = qt.QHBoxLayout()
        hbox.addWidget(override_checkbox)
        hbox.addWidget(input_widget)

        layout.addRow(label, hbox)

        widgets[option_id] = {
            "checkbox": override_checkbox,
            "widget": input_widget,
            "type": option_type,
        }

    add_separator()

    layout.addRow("Command to execute:", command_text_edit)

    def copy_command():
        command = generate_command()
        c = qt.QApplication.clipboard()
        if c:
            c.setText(command)
            showInfo("Command copied to clipboard.")
        else:
            showInfo(
                "Failed to copy command to clipboard; couldn't access clipboard."
            )

    copy_button = qt.QPushButton(
        "Copy Command (to execute it in your terminal)"
    )
    copy_button.clicked.connect(copy_command)
    layout.addRow(copy_button)

    terminal = detect_terminal()
    if terminal:
        terminal_button = qt.QPushButton(
            f"Open in {pathlib.Path(terminal[0]).name}"
        )

        def terminal_button_click():
            backend = _resolve_backend_executable()
            argv = [backend, "-i", *generate_command_params()]
            _launch_in_terminal(terminal, argv, keep_open=True)

        terminal_button.clicked.connect(terminal_button_click)
        layout.addRow(terminal_button)

    def on_ok():
        update_command_text()
        dialog.close()

    add_separator()

    ok_button = qt.QPushButton("OK")
    ok_button.clicked.connect(on_ok)
    layout.addRow(ok_button)

    dialog.setLayout(layout)
    update_command_text()
    dialog.show()


action = qt.QAction("typ2anki", mw)
qt.qconnect(action.triggered, openBackendSetup)
mw.form.menuTools.addAction(action)
