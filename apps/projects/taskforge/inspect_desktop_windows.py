import ctypes
import win32gui
import win32process
import psutil

u32 = ctypes.windll.user32
hdesk = u32.OpenDesktopW("default", 0, False, 0x01FF)
u32.SetThreadDesktop(hdesk)

wins = []
def enum_cb(hwnd, _):
    if not win32gui.IsWindowVisible(hwnd):
        return
    txt = win32gui.GetWindowText(hwnd)
    if not txt:
        return
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    try:
        pname = psutil.Process(pid).name()
    except Exception:
        pname = "unknown"
    rect = win32gui.GetWindowRect(hwnd)
    # Filter out 0-size or offscreen dummy helper windows
    w = rect[2] - rect[0]
    h = rect[3] - rect[1]
    if w > 10 and h > 10:
        wins.append((hwnd, pid, pname, txt, rect))

win32gui.EnumWindows(enum_cb, None)
print(f"Total visible windows found: {len(wins)}")
for w in wins:
    print(f"HWND {w[0]}: PID={w[1]} ({w[2]}) | Title: '{w[3]}' | Bounds: {w[4]}")
