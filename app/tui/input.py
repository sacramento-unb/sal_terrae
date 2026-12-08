"""Cross-platform raw keyboard and SGR mouse input reader (POSIX termios + Windows msvcrt)."""
import os
import re
import select
import time

try:
    import termios
    import tty

    HAS_TERMIOS = True
except ImportError:
    termios = None
    tty = None
    HAS_TERMIOS = False

try:
    import msvcrt

    HAS_MSVCRT = True
except ImportError:
    msvcrt = None
    HAS_MSVCRT = False

_ESCAPE_MAPPING = {
    "\x1b[A": "UP",
    "\x1b[B": "DOWN",
    "\x1b[C": "RIGHT",
    "\x1b[D": "LEFT",
    "\x1bOA": "UP",
    "\x1bOB": "DOWN",
    "\x1bOC": "RIGHT",
    "\x1bOD": "LEFT",
    "\x1b[5~": "PGUP",
    "\x1b[6~": "PGDN",
    "\x1b[H": "HOME",
    "\x1b[F": "END",
    "\x1b[3~": "DEL",
    "\x1b[Z": "SHIFT_TAB",
}

_MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")


def read_key_windows() -> str:
    if not HAS_MSVCRT or not msvcrt.kbhit():
        return ""
    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):
        ext = msvcrt.getwch() if msvcrt.kbhit() else ""
        win_map = {
            "H": "UP",
            "P": "DOWN",
            "M": "RIGHT",
            "K": "LEFT",
            "I": "PGUP",
            "Q": "PGDN",
            "G": "HOME",
            "O": "END",
            "S": "DEL",
        }
        return win_map.get(ext, "")
    if ch == "\x1b":
        seq = ch
        deadline = time.monotonic() + 0.02
        while time.monotonic() < deadline:
            if msvcrt.kbhit():
                nxt = msvcrt.getwch()
                seq += nxt
                if seq.startswith("\x1b[<") and nxt in ("M", "m"):
                    break
                if len(seq) >= 6 or (len(seq) >= 3 and 64 <= ord(nxt) <= 126):
                    break
            else:
                time.sleep(0.002)
        mouse = _MOUSE_RE.fullmatch(seq)
        if mouse:
            return f"MOUSE:{mouse.group(1)};{mouse.group(2)};{mouse.group(3)};{mouse.group(4)}"
        return _ESCAPE_MAPPING.get(seq, "ESC" if seq == "\x1b" else "")
    if ch in ("\r", "\n"):
        return "ENTER"
    if ch == "\t":
        return "TAB"
    if ch in ("\x7f", "\x08"):
        return "BACKSPACE"
    if ch == "\x03":
        return "CTRL_C"
    if ch == "\x04":
        return "CTRL_D"
    if ch == "\x0c":
        return "CTRL_L"
    if ch == "\x15":
        return "CTRL_U"
    return ch


def read_key_posix(fd: int) -> str:
    ch = os.read(fd, 1)
    if not ch:
        return ""
    if ch == b"\x1b":
        seq = ch
        while True:
            r, _, _ = select.select([fd], [], [], 0.015)
            if not r:
                break
            nxt = os.read(fd, 1)
            if not nxt:
                break
            seq += nxt
            if seq.startswith(b"\x1b[<"):
                if seq[-1:] in (b"M", b"m"):
                    break
            elif len(seq) >= 6 or (len(seq) >= 3 and 64 <= seq[-1] <= 126):
                break
        s = seq.decode("utf-8", "replace")
        mouse = _MOUSE_RE.fullmatch(s)
        if mouse:
            return f"MOUSE:{mouse.group(1)};{mouse.group(2)};{mouse.group(3)};{mouse.group(4)}"
        return _ESCAPE_MAPPING.get(s, "ESC" if s == "\x1b" else "")
    if ch in (b"\r", b"\n"):
        return "ENTER"
    if ch == b"\t":
        return "TAB"
    if ch in (b"\x7f", b"\x08"):
        return "BACKSPACE"
    if ch == b"\x03":
        return "CTRL_C"
    if ch == b"\x04":
        return "CTRL_D"
    if ch == b"\x0c":
        return "CTRL_L"
    if ch == b"\x15":
        return "CTRL_U"

    b0 = ch[0]
    extra = 0
    if (b0 & 0xE0) == 0xC0:
        extra = 1
    elif (b0 & 0xF0) == 0xE0:
        extra = 2
    elif (b0 & 0xF8) == 0xF0:
        extra = 3
    for _ in range(extra):
        r, _, _ = select.select([fd], [], [], 0.01)
        if r:
            ch += os.read(fd, 1)
    return ch.decode("utf-8", "replace")


def edit_text_buffer(buf: str, cursor: int, key: str) -> tuple[str, int]:
    if key == "BACKSPACE":
        if cursor > 0:
            buf = buf[:cursor - 1] + buf[cursor:]
            cursor -= 1
    elif key == "DEL":
        if cursor < len(buf):
            buf = buf[:cursor] + buf[cursor + 1:]
    elif key == "LEFT":
        cursor = max(0, cursor - 1)
    elif key == "RIGHT":
        cursor = min(len(buf), cursor + 1)
    elif key == "HOME":
        cursor = 0
    elif key == "END":
        cursor = len(buf)
    elif key == "CTRL_U":
        buf = ""
        cursor = 0
    elif len(key) == 1 and key.isprintable():
        buf = buf[:cursor] + key + buf[cursor:]
        cursor += 1
    return buf, cursor
