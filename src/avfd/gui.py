"""A window to type a problem statement into.

Deliberately thin: show a text box, return a string or None. All precedence and
validation logic lives in avfd.input, so this module can be swapped for another
toolkit without touching the CLI.
"""
from __future__ import annotations

from avfd.input import GuiUnavailableError

TEMPLATE = """\
# Describe the problem for the Committee. Lines starting with '#' are ignored.
#
# Useful to include:
#   - the decision you actually face, and what hangs on it
#   - constraints that are not negotiable
#   - what you have already tried or ruled out, and why
"""

TK_HINT = (
    "The graphical composer needs Tk, which this Python lacks.\n"
    "Fix with either:\n"
    "  uv python pin 3.12.13   (managed interpreter, ships Tk — no sudo)\n"
    "  sudo apt install python3-tk\n"
    "Or supply the problem another way: as an argument, --file PATH, or on stdin."
)


def strip_comments(text: str) -> str:
    """Drop template comment lines, in the manner of a git commit message."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def compose_problem(initial: str = "") -> str | None:
    """Open a composer window. Returns the text, or None if cancelled."""
    try:
        import tkinter as tk
        from tkinter import font as tkfont
    except ImportError as exc:  # pragma: no cover - depends on the interpreter
        raise GuiUnavailableError(TK_HINT) from exc

    result: dict[str, str | None] = {"text": None}

    root = tk.Tk()
    root.title("A Victory for Democracy — compose a problem")
    root.geometry("860x620")
    root.minsize(520, 360)

    frame = tk.Frame(root, padx=12, pady=12)
    frame.pack(fill="both", expand=True)

    tk.Label(
        frame,
        text="The Committee advises. The Prime Minister decides.",
        anchor="w",
        fg="#666666",
    ).pack(fill="x", pady=(0, 8))

    editor = tk.Frame(frame)
    editor.pack(fill="both", expand=True)

    scroll = tk.Scrollbar(editor)
    scroll.pack(side="right", fill="y")

    text = tk.Text(
        editor,
        wrap="word",
        undo=True,
        font=tkfont.nametofont("TkTextFont"),
        yscrollcommand=scroll.set,
        padx=8,
        pady=8,
    )
    text.pack(side="left", fill="both", expand=True)
    scroll.config(command=text.yview)
    text.insert("1.0", initial or TEMPLATE)

    status = tk.Label(frame, text="", anchor="w", fg="#666666")
    status.pack(fill="x", pady=(8, 0))

    def update_count(_event=None):
        body = strip_comments(text.get("1.0", "end-1c")).strip()
        words = len(body.split())
        status.config(text=f"{len(body)} characters, {words} words     Ctrl+Enter to submit, Esc to cancel")

    def submit(_event=None):
        result["text"] = strip_comments(text.get("1.0", "end-1c"))
        root.destroy()

    def cancel(_event=None):
        result["text"] = None
        root.destroy()

    buttons = tk.Frame(frame)
    buttons.pack(fill="x", pady=(10, 0))
    tk.Button(buttons, text="Convene the Committee", command=submit, default="active").pack(side="right")
    tk.Button(buttons, text="Cancel", command=cancel).pack(side="right", padx=(0, 8))

    text.bind("<KeyRelease>", update_count)
    root.bind("<Control-Return>", submit)
    root.bind("<Escape>", cancel)
    root.protocol("WM_DELETE_WINDOW", cancel)

    update_count()
    text.focus_set()
    # Put the cursor past the template so typing starts in the right place.
    text.mark_set("insert", "end-1c")
    root.mainloop()

    return result["text"]
