import tkinter as tk
from tkinter import scrolledtext, messagebox
import subprocess
import sys
import shutil
import os
import getpass
import datetime
import platform
from typing import Callable, Dict, List

from linux_helper import get_ai_suggestion, EXAMPLE_COMMANDS


def _run_subprocess(args: List[str]) -> str:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False)
        return proc.stdout or proc.stderr or "(no output)"
    except Exception as e:
        return f"Subprocess error: {e}"


def _fallback_ls() -> str:
    try:
        entries = os.listdir('.')
        return "\n".join(sorted(entries)) + "\n"
    except Exception as e:
        return f"ls fallback error: {e}"


def _fallback_pwd() -> str:
    return os.getcwd() + "\n"


def _fallback_whoami() -> str:
    return getpass.getuser() + "\n"


def _fallback_date() -> str:
    return datetime.datetime.now().strftime('%c') + "\n"


def _fallback_uname() -> str:
    u = platform.uname()
    return f"{u.system} {u.node} {u.release} {u.version} {u.machine} {u.processor}\n"


def _fallback_ip(cmd: List[str]) -> str:
    # Prefer running the system `ip` command when available, else list interfaces
    if shutil.which(cmd[0]):
        return _run_subprocess(cmd)
    try:
        ifaces = os.listdir('/sys/class/net')
        return "\n".join(ifaces) + "\n"
    except Exception as e:
        return f"ip fallback error: {e}"


FALLBACKS: Dict[str, Callable[..., str]] = {
    "ls": lambda *_: _fallback_ls(),
    "pwd": lambda *_: _fallback_pwd(),
    "whoami": lambda *_: _fallback_whoami(),
    "date": lambda *_: _fallback_date(),
    "uname": lambda *_: _fallback_uname(),
    "ip": lambda cmd: _fallback_ip(cmd),
}


def run_command(cmd_key: str) -> str:
    """Run an example command from EXAMPLE_COMMANDS with fallbacks.

    Returns the command output or a descriptive error string.
    """
    try:
        cmd = EXAMPLE_COMMANDS.get(cmd_key)
        if not cmd:
            return "Unknown command key"

        # If executable exists, run it (handles multi-arg commands)
        if shutil.which(cmd[0]):
            return _run_subprocess(cmd)

        # Otherwise call fallback if available
        fb = FALLBACKS.get(cmd_key)
        if fb:
            return fb(cmd)

        return f"Command '{cmd[0]}' not found and no fallback available."
    except Exception as e:
        return f"Execution error: {e}"


class SimpleGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Linux Helper — GUI")

        self.query_label = tk.Label(root, text="Ask for help:")
        self.query_label.grid(row=0, column=0, sticky='w')

        self.query_entry = tk.Entry(root, width=60)
        self.query_entry.grid(row=0, column=1, padx=6, pady=6)

        self.suggest_btn = tk.Button(root, text="Suggest", command=self.suggest)
        self.suggest_btn.grid(row=0, column=2, padx=6)

        self.suggestion_var = tk.StringVar(value="Suggestion: —")
        self.suggestion_label = tk.Label(root, textvariable=self.suggestion_var)
        self.suggestion_label.grid(row=1, column=0, columnspan=3, sticky='w', padx=6)

        self.exec_btn = tk.Button(root, text="Execute Suggested", command=self.execute_suggestion)
        self.exec_btn.grid(row=2, column=0, padx=6, pady=6)

        self.output_box = scrolledtext.ScrolledText(root, width=80, height=20)
        self.output_box.grid(row=3, column=0, columnspan=3, padx=6, pady=6)

        self.suggested_key: str | None = None

    def suggest(self) -> None:
        q = self.query_entry.get().strip()
        if not q:
            messagebox.showinfo("Empty query", "Please enter a question or request.")
            return
        suggestion = get_ai_suggestion(q)
        self.suggested_key = suggestion
        if suggestion in EXAMPLE_COMMANDS:
            cmd = ' '.join(EXAMPLE_COMMANDS[suggestion])
            self.suggestion_var.set(f"Suggestion: {suggestion} -> {cmd}")
        else:
            self.suggestion_var.set("Suggestion: NONE — no safe command found")

    def execute_suggestion(self) -> None:
        if not self.suggested_key or self.suggested_key not in EXAMPLE_COMMANDS:
            messagebox.showwarning("No command", "No suggested safe command to execute.")
            return
        out = run_command(self.suggested_key)
        self.output_box.delete('1.0', tk.END)
        self.output_box.insert(tk.END, out)


def main() -> None:
    root = tk.Tk()
    app = SimpleGUI(root)
    root.mainloop()


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f"GUI failed: {e}")
        sys.exit(1)
