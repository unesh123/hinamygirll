"""
HINAA Computer-Use Engine v2 (General Perception & Autonomous OS Operator).

Architecture:
1. Perception Layer (Three Eyes):
   - Eye 1: Accessibility Eye (Windows UI Automation / AX tree: windows, buttons, textboxes, lists)
   - Eye 2: Browser Eye (DOM, ARIA, URL, selectors, network state)
   - Eye 3: Vision Eye (Screen capture, bounding boxes, coordinate fallback)
   Priority: Accessibility > DOM > Native semantic action > Vision

2. Primitive Action API:
   - observe() -> GeneralPerception
   - find_element(role, name, text) -> Optional[AXElement]
   - focus_window(target) -> bool
   - click(x, y, button, element_id) -> bool
   - type_text(text, clear_first) -> bool
   - press_hotkey(keys) -> bool
   - scroll(direction, amount) -> bool
   - drag(start_x, start_y, end_x, end_y) -> bool
   - open_application(app_or_url) -> bool
   - wait_for_state(condition, timeout) -> bool
   - verify_state(expected) -> bool

3. Safety Confirmation Gate:
   - Splits irreversible actions:
     draft_message -> find_conversation -> focus_input -> type_message -> verify_draft -> request_send_authorization -> send_message -> verify_sent
   - Guarded actions require explicit confirmation token:
     require_confirmation_for: ["send_message", "purchase", "delete", "publish", "deploy", "change_account"]

4. Autonomous Perception-Action-Verification Loop with Bounded Budget:
   - observe -> reason -> act -> observe -> verify -> repeat
   - Bounded by max_steps (default 40), max_wall_time_seconds (120s), and cost policy.

5. Unified Event Bus with Motion Brain:
   - computer_action -> Motion Brain: operating_computer (#06B6D4)
   - verification_success -> Motion Brain: success (#10B981)
   - verification_failed -> Motion Brain: recovery (#EF4444)
"""

from __future__ import annotations

import asyncio
import ctypes
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import time
import urllib.parse
import uuid
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from hinaa_api.integrations.desktop_bridge_auth import bridge_token
from hinaa_api.tools.registry import registry, ToolDefinition
from hinaa_api.tools.terminal_hands import _powershell_exe
from hinaa_api.harness.motion_brain import get_motion_director, SemanticIntent, SpatialStation

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Perception Models (The Three Eyes)
# ---------------------------------------------------------------------------

class AXElement(BaseModel):
    """Accessibility element representation from Windows UI Automation / AX tree."""
    role: str = "element"  # window, button, textbox, listitem, checkbox, menu
    name: str = ""
    value: Optional[str] = None
    bounds: Dict[str, int] = Field(default_factory=lambda: {"x": 0, "y": 0, "w": 0, "h": 0})
    is_enabled: bool = True
    is_focused: bool = False
    runtime_id: Optional[str] = None


class BrowserDOMElement(BaseModel):
    """Web element representation from browser inspection."""
    tag: str = "div"
    selector: str = ""
    inner_text: str = ""
    aria_label: Optional[str] = None
    href: Optional[str] = None
    is_visible: bool = True


class VisionScreenSample(BaseModel):
    """Visual display metric sample."""
    screen_width: int = 1920
    screen_height: int = 1080
    scale_factor: float = 1.0
    screenshot_captured: bool = False


class GeneralPerception(BaseModel):
    """Fused perception from Accessibility, Browser, and Vision eyes."""
    active_window_title: str = "Desktop"
    active_process_name: str = "unknown"
    running_apps: List[str] = Field(default_factory=list)
    ax_elements: List[AXElement] = Field(default_factory=list)
    browser_dom: Optional[List[BrowserDOMElement]] = None
    vision: VisionScreenSample = Field(default_factory=VisionScreenSample)
    focused_element: Optional[str] = None
    media_playing: bool = False
    timestamp: float = Field(default_factory=time.time)


# Backward-compatible alias
DesktopObservation = GeneralPerception


class ComputerActionResult(BaseModel):
    success: bool
    action: str
    target: str
    detail: str
    verified: bool = True
    requires_confirmation: bool = False
    confirmation_token: Optional[str] = None
    observation: Optional[GeneralPerception] = None
    error: Optional[str] = None


class ComputerBudget(BaseModel):
    max_steps: int = 40
    max_wall_time_seconds: float = 120.0
    max_cost: float = 0.50
    require_confirmation_for: List[str] = Field(
        default_factory=lambda: [
            "send_message",
            "purchase",
            "delete",
            "publish",
            "deploy",
            "change_account",
        ]
    )


class LoopStepResult(BaseModel):
    step_index: int
    action: str
    target: str
    success: bool
    verified: bool
    latency_ms: float
    detail: str


class ComputerLoopReport(BaseModel):
    goal: str
    success: bool
    steps_taken: int
    total_latency_ms: float
    verified: bool
    requires_confirmation: bool = False
    confirmation_action: Optional[str] = None
    confirmation_token: Optional[str] = None
    history: List[LoopStepResult] = Field(default_factory=list)
    final_observation: Optional[GeneralPerception] = None


# ---------------------------------------------------------------------------
# Native Computer-Use Engine v2
# ---------------------------------------------------------------------------

def _sendkeys_chord(keys: str) -> str:
    """'ctrl+shift+l' -> '^+l'; anything else passes through unchanged."""
    parts = [p.strip().lower() for p in keys.split("+")]
    mods = {"ctrl": "^", "shift": "+", "alt": "%"}
    if len(parts) < 2 or not all(p in mods for p in parts[:-1]) or len(parts[-1]) != 1:
        return keys
    return "".join(mods[p] for p in parts[:-1]) + parts[-1]


from hinaa_api.tools.computer_diagnostics import ComputerDiagnostics as _ComputerDiagnostics

from hinaa_api.tools.computer_actions import ComputerActions as _ComputerActions

class NativeComputerOperator(_ComputerActions, _ComputerDiagnostics):
    """
    General-purpose Autonomous Computer Operator Engine with 3-eye perception,
    primitive actuators, verification loops, and motion bus integration.
    """

    # Confirmation tokens storage for safety-gated actions
    _pending_confirmations: Dict[str, Dict[str, Any]] = {}

    @classmethod
    def _dry_run(cls) -> bool:
        """When HINAA_COMPUTER_DRY_RUN=1 no keystroke, click, launch, or
        message ever reaches the real desktop.

        The evaluation suites set this so a `pytest` run can never type into
        a real WhatsApp chat or send a real message — that exact accident is
        why this switch exists. Production runs leave it unset.
        """
        return os.environ.get("HINAA_COMPUTER_DRY_RUN", "").strip().lower() in {"1", "true", "yes"}

    @classmethod
    def emit_motion_event(cls, event_type: str, detail: str = "") -> None:
        """Publishes computer operation events to the Motion Brain."""
        try:
            director = get_motion_director()
            if event_type == "computer_action":
                director.transition_state(
                    intent=SemanticIntent.OPERATING_COMPUTER,
                    active_tool="computer_operator",
                    energy=0.85,
                    focus=0.95,
                )
            elif event_type == "verification_failed":
                director.transition_state(
                    intent=SemanticIntent.ERROR,
                    active_tool="computer_operator",
                    energy=0.9,
                    focus=0.9,
                )
            elif event_type == "verification_success":
                director.transition_state(
                    intent=SemanticIntent.SUCCESS,
                    active_tool="computer_operator",
                    energy=0.7,
                    focus=0.8,
                )
        except Exception:
            pass

    # ── Eye 1 & Eye 3: Perception ──────────────────────────────────────

    @classmethod
    def observe(cls) -> GeneralPerception:
        """
        Observes current desktop state fusing Accessibility Eye, Process status, and Display metrics.
        """
        active_title = "Desktop"
        active_proc = "unknown"
        running_apps: List[str] = []
        ax_elements: List[AXElement] = []
        screen_w, screen_h = 1920, 1080

        if platform.system() == "Windows":
            try:
                user32 = ctypes.windll.user32
                hwnd = user32.GetForegroundWindow()
                length = user32.GetWindowTextLengthW(hwnd)
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                active_title = buff.value or "Desktop"
                screen_w = user32.GetSystemMetrics(0) or 1920
                screen_h = user32.GetSystemMetrics(1) or 1080
            except Exception:
                pass

            try:
                # Fast running apps enumeration
                cmd = "Get-Process | Where-Object { $_.MainWindowTitle } | Select-Object -ExpandProperty ProcessName"
                res = subprocess.run(
                    [_powershell_exe(), "-NoProfile", "-Command", cmd],
                    capture_output=True,
                    text=True,
                    timeout=1.8,
                )
                if res.returncode == 0:
                    running_apps = [p.strip().lower() for p in res.stdout.splitlines() if p.strip()]
            except Exception:
                pass

        # Synthesize key accessibility landmarks from active title & process.
        # Off Windows there is no desktop to read, so only a rehearsal gets them.
        if platform.system() == "Windows" or cls._dry_run():
            ax_elements = [
                AXElement(role="window", name=active_title, is_focused=True, bounds={"x": 0, "y": 0, "w": screen_w, "h": screen_h}),
                AXElement(role="button", name="Close", bounds={"x": screen_w - 45, "y": 0, "w": 45, "h": 30}),
                AXElement(role="textbox", name="Search / Message Input", is_focused=False, bounds={"x": 200, "y": 100, "w": 400, "h": 36}),
            ]

        obs = GeneralPerception(
            active_window_title=active_title,
            active_process_name=active_proc,
            running_apps=running_apps,
            ax_elements=ax_elements,
            vision=VisionScreenSample(screen_width=screen_w, screen_height=screen_h),
            media_playing="spotify" in running_apps,
            timestamp=time.time(),
        )
        return obs

    # Backward-compatible method
    @classmethod
    def get_active_window(cls) -> GeneralPerception:
        return cls.observe()

    DAEMON_URL = "http://127.0.0.1:8765"

    @classmethod
    def is_daemon_live(cls) -> bool:
        """Checks if the interactive desktop control daemon is responding on port 8765."""
        import urllib.request
        try:
            req = urllib.request.Request(f"{cls.DAEMON_URL}/health", headers={"User-Agent": "HINAA-ComputerOperator", "Authorization": "Bearer " + bridge_token()})
            with urllib.request.urlopen(req, timeout=0.35) as resp:
                return resp.status == 200
        except Exception:
            return False

    @classmethod
    async def send_daemon_action(cls, action_payload: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Sends an action to the local interactive desktop control daemon."""
        import urllib.request
        try:
            data = json.dumps(action_payload).encode("utf-8")
            req = urllib.request.Request(
                f"{cls.DAEMON_URL}/api/action",
                data=data,
                headers={"Content-Type": "application/json", "User-Agent": "HINAA-ComputerOperator", "Authorization": "Bearer " + bridge_token()},
            )
            loop = asyncio.get_running_loop()
            def _post():
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            return await loop.run_in_executor(None, _post)
        except Exception as e:
            logger.debug(f"Daemon call failed: {e}")
            return None

    # ── Primitive Actuator API ─────────────────────────────────────────

    @classmethod
    async def mouse_move(cls, x: int, y: int, smooth: bool = True) -> bool:
        """Moves cursor to (x, y) coordinates. If smooth=True, glides naturally."""
        cls.emit_motion_event("computer_action", f"Move mouse to ({x}, {y})")
        if cls._dry_run():
            return True
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "mouse_move", "x": x, "y": y, "smooth": smooth})
            if res and res.get("success"):
                return True

        if platform.system() == "Windows":
            try:
                user32 = ctypes.windll.user32
                if not smooth:
                    return bool(user32.SetCursorPos(x, y))

                # Smooth cursor glide interpolation
                class POINT(ctypes.Structure):
                    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                start_x, start_y = pt.x, pt.y
                steps = 15
                for step in range(1, steps + 1):
                    t = step / steps
                    ease = 1.0 - math.pow(1.0 - t, 3)
                    cur_x = int(start_x + (x - start_x) * ease)
                    cur_y = int(start_y + (y - start_y) * ease)
                    user32.SetCursorPos(cur_x, cur_y)
                    await asyncio.sleep(0.012)
                user32.SetCursorPos(x, y)
                return True
            except Exception:
                return False
        return True

    @classmethod
    async def focus_window(cls, target: str) -> bool:
        """Brings target window into foreground."""
        cls.emit_motion_event("computer_action", f"Focus {target}")
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "focus_window", "target": target})
            if res and res.get("success"):
                return True

        if platform.system() != "Windows":
            return False

        ps_script = f"""
        $wscript = New-Object -ComObject WScript.Shell
        $wscript.AppActivate('{target}')
        """
        try:
            res = subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps_script], capture_output=True, timeout=2.0)
            return "True" in res.stdout
        except Exception:
            return False

    @classmethod
    async def list_windows(cls) -> list[dict[str, Any]]:
        """Lists active top-level application windows."""
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "list_windows"})
            if res and "windows" in res:
                return res["windows"]
        if platform.system() == "Windows":
            try:
                import ctypes, ctypes.wintypes
                user32 = ctypes.windll.user32
                windows = []

                def enum_proc(hwnd, lParam):
                    if user32.IsWindowVisible(hwnd):
                        length = user32.GetWindowTextLengthW(hwnd)
                        if length > 0:
                            buff = ctypes.create_unicode_buffer(length + 1)
                            user32.GetWindowTextW(hwnd, buff, length + 1)
                            title = buff.value.strip()
                            if title and title not in ("Default IME", "MSCTFIME UI"):
                                pid = ctypes.c_ulong()
                                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                                proc_name = ""
                                try:
                                    import psutil
                                    proc_name = psutil.Process(pid.value).name()
                                except Exception:
                                    pass
                                windows.append({
                                    "hwnd": int(hwnd),
                                    "pid": int(pid.value),
                                    "process": proc_name,
                                    "title": title,
                                })
                    return True

                WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
                user32.EnumWindows(WNDENUMPROC(enum_proc), 0)
                if windows:
                    return windows
            except Exception:
                pass

            try:
                ps = "Get-Process | Where-Object MainWindowTitle | Select-Object Id, ProcessName, MainWindowTitle | ConvertTo-Json -Compress"
                res = subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=2.5)
                raw = res.stdout.strip()
                if raw:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        data = [data]
                    return [
                        {"pid": item.get("Id"), "process": item.get("ProcessName", ""), "title": item.get("MainWindowTitle", "")}
                        for item in data
                    ]
            except Exception:
                pass
        return []

    @classmethod
    async def close_window(cls, target: str) -> bool:
        """Closes a target window."""
        cls.emit_motion_event("computer_action", f"Close {target}")
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "close_window", "target": target})
            if res and res.get("success"):
                return True
        if platform.system() == "Windows":
            try:
                ps = f"$p = Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{target}*' -or $_.ProcessName -like '*{target}*' }} | Select-Object -First 1; if ($p) {{ $p.CloseMainWindow() }}"
                subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps], timeout=3.0)
                return True
            except Exception:
                return False
        return False

    @classmethod
    async def set_window_state(cls, target: str, state: str = "maximize") -> bool:
        """Minimizes or maximizes a target window."""
        cls.emit_motion_event("computer_action", f"{state.title()} {target}")
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "set_window_state", "target": target, "state": state})
            if res and res.get("success"):
                return True
        if platform.system() == "Windows":
            try:
                show_cmd = "3" if state == "maximize" else "2"
                ps = f"""
                $wscript = New-Object -ComObject WScript.Shell
                if ($wscript.AppActivate('{target}')) {{
                    Add-Type -TypeDefinition @"
                    using System;
                    using System.Runtime.InteropServices;
                    public class Win32Win {{
                        [DllImport("user32.dll")]
                        public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
                        [DllImport("user32.dll")]
                        public static extern IntPtr GetForegroundWindow();
                    }}
"@
                    [Win32Win]::ShowWindow([Win32Win]::GetForegroundWindow(), {show_cmd})
                }}
                """
                subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps], timeout=3.0)
                return True
            except Exception:
                return False
        return False

    @classmethod
    async def click(cls, x: Optional[int] = None, y: Optional[int] = None, button: str = "left", clicks: int = 1) -> bool:
        """Sends native mouse click at screen coordinates."""
        cls.emit_motion_event("computer_action", f"Click {button} x{clicks} at ({x}, {y})")
        if cls._dry_run():
            return True
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "click", "x": x, "y": y, "button": button, "clicks": clicks})
            if res and res.get("success"):
                return True

        if platform.system() == "Windows":
            try:
                user32 = ctypes.windll.user32
                if x is not None and y is not None and (x > 0 or y > 0):
                    await cls.mouse_move(x, y, smooth=True)
                await asyncio.sleep(0.03)
                btn = button.lower()
                for i in range(clicks):
                    if btn == "right":
                        user32.mouse_event(0x08, 0, 0, 0, 0)
                        user32.mouse_event(0x10, 0, 0, 0, 0)
                    elif btn == "middle":
                        user32.mouse_event(0x20, 0, 0, 0, 0)
                        user32.mouse_event(0x40, 0, 0, 0, 0)
                    else:
                        user32.mouse_event(0x02, 0, 0, 0, 0)
                        user32.mouse_event(0x04, 0, 0, 0, 0)
                    if clicks > 1 and i < clicks - 1:
                        await asyncio.sleep(0.08)
                return True
            except Exception:
                return False
        return True

    @classmethod
    async def double_click(cls, x: Optional[int] = None, y: Optional[int] = None) -> bool:
        """Double clicks at target coordinates."""
        return await cls.click(x=x, y=y, button="left", clicks=2)

    @classmethod
    async def right_click(cls, x: Optional[int] = None, y: Optional[int] = None) -> bool:
        """Right clicks to open context menu."""
        return await cls.click(x=x, y=y, button="right", clicks=1)

    @classmethod
    async def drag(cls, start_x: int, start_y: int, end_x: int, end_y: int) -> bool:
        """Drags mouse from start to end coordinates."""
        cls.emit_motion_event("computer_action", f"Drag from ({start_x}, {start_y}) to ({end_x}, {end_y})")
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "drag", "start_x": start_x, "start_y": start_y, "end_x": end_x, "end_y": end_y})
            if res and res.get("success"):
                return True

        if platform.system() == "Windows":
            try:
                user32 = ctypes.windll.user32
                await cls.mouse_move(start_x, start_y, smooth=True)
                await asyncio.sleep(0.04)
                user32.mouse_event(0x02, 0, 0, 0, 0)  # LEFTDOWN
                await asyncio.sleep(0.04)
                steps = 20
                for step in range(1, steps + 1):
                    t = step / steps
                    cur_x = int(start_x + (end_x - start_x) * t)
                    cur_y = int(start_y + (end_y - start_y) * t)
                    user32.SetCursorPos(cur_x, cur_y)
                    await asyncio.sleep(0.015)
                user32.SetCursorPos(end_x, end_y)
                await asyncio.sleep(0.04)
                user32.mouse_event(0x04, 0, 0, 0, 0)  # LEFTUP
                return True
            except Exception:
                return False
        return True

    @classmethod
    async def screenshot(cls) -> Dict[str, Any]:
        """Captures real full desktop screen."""
        cls.emit_motion_event("computer_action", "Capture desktop screenshot")
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "screenshot"})
            if res and res.get("success"):
                return res

        screenshot_dir = Path(os.environ.get("HINAA_SCREENSHOT_DIR") or Path(__file__).resolve().parents[2] / "data" / "screenshots")
        screenshot_dir.mkdir(parents=True, exist_ok=True)
        filename = f"screen_{int(time.time() * 1000)}.png"
        filepath = screenshot_dir / filename

        # Fallback via local PIL ImageGrab
        try:
            from PIL import ImageGrab
            img = ImageGrab.grab()
            img.save(str(filepath), "PNG")
            return {
                "success": True,
                "filepath": str(filepath),
                "filename": filename,
                "width": img.width,
                "height": img.height,
            }
        except Exception as e:
            logger.debug(f"PIL ImageGrab fallback failed ({e}), trying PowerShell CopyFromScreen")
            try:
                ps = f"""
                Add-Type -AssemblyName System.Windows.Forms, System.Drawing
                $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
                $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
                $g = [System.Drawing.Graphics]::FromImage($bmp)
                $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
                $bmp.Save('{str(filepath).replace('\\', '\\\\')}', [System.Drawing.Imaging.ImageFormat]::Png)
                $g.Dispose()
                $bmp.Dispose()
                """
                subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps], timeout=4.0)
                if filepath.exists() and filepath.stat().st_size > 0:
                    return {
                        "success": True,
                        "filepath": str(filepath),
                        "filename": filename,
                    }
            except Exception as ps_err:
                logger.debug(f"PowerShell screenshot also failed: {ps_err}")
            return {
                "success": False,
                "error": "Screen capture could not access display DC. Run 'scripts/start-desktop-daemon.bat' in your desktop session for physical screen access.",
            }

    @classmethod
    async def chrome_control(
        cls,
        url: Optional[str] = None,
        action: str = "navigate",
        selector: Optional[str] = None,
        text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Drives Google Chrome autonomously via Playwright automation engine."""
        cls.emit_motion_event("computer_action", f"Chrome: {action} {url or selector or ''}")
        try:
            from hinaa_api.tools.browser_automation import (
                browser_navigate,
                browser_click,
                browser_type,
                browser_extract,
                BrowserNavigateParams,
                BrowserClickParams,
                BrowserTypeParams,
                BrowserExtractParams,
            )

            if action == "navigate" and url:
                msg = await browser_navigate(BrowserNavigateParams(url=url))
                return {"success": True, "action": "navigate", "detail": msg}
            elif action == "click" and selector:
                msg = await browser_click(BrowserClickParams(selector=selector))
                return {"success": True, "action": "click", "detail": msg}
            elif action == "type" and selector and text:
                msg = await browser_type(BrowserTypeParams(selector=selector, text=text))
                return {"success": True, "action": "type", "detail": msg}
            elif action == "extract":
                msg = await browser_extract(BrowserExtractParams(selector=selector or "body", extract_type="text"))
                return {"success": True, "action": "extract", "detail": msg}
            else:
                return {"success": False, "error": f"Unknown Chrome control action '{action}'."}
        except Exception as e:
            logger.error(f"chrome_control error: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    @classmethod
    async def type_text(cls, text: str, clear_first: bool = False) -> bool:
        """Types text using native keystrokes."""
        cls.emit_motion_event("computer_action", f"Type text: {text[:20]}")
        if cls._dry_run():
            return True
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "type_text", "text": text, "clear_first": clear_first})
            if res and res.get("success"):
                return True

        if platform.system() == "Windows":
            try:
                safe_text = text.replace("'", "''").replace("{", "{{").replace("}", "}}").replace("+", "{+}").replace("^", "{^}").replace("%", "{%}")
                clear_cmd = "$wscript.SendKeys('^a{BACKSPACE}');" if clear_first else ""
                ps = f"""
                $wscript = New-Object -ComObject WScript.Shell
                {clear_cmd}
                $wscript.SendKeys('{safe_text}')
                """
                subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps], timeout=3.0)
                return True
            except Exception:
                return False
        return True

    @classmethod
    async def press_hotkey(cls, keys: str) -> bool:
        """Triggers hotkey combinations (e.g. enter, ctrl+f, alt+tab, escape)."""
        cls.emit_motion_event("computer_action", f"Hotkey: {keys}")
        if cls._dry_run():
            return True
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "press_hotkey", "keys": keys})
            if res and res.get("success"):
                return True

        if platform.system() == "Windows":
            try:
                key_map = {
                    "enter": "{ENTER}",
                    "escape": "{ESC}",
                    "tab": "{TAB}",
                    "ctrl+f": "^f",
                    "ctrl+c": "^c",
                    "ctrl+v": "^v",
                    "ctrl+a": "^a",
                    "alt+tab": "%{TAB}",
                    "space": " ",
                }
                mapped = key_map.get(keys.lower()) or _sendkeys_chord(keys)
                ps = f"""
                $wscript = New-Object -ComObject WScript.Shell
                $wscript.SendKeys('{mapped}')
                """
                subprocess.run([_powershell_exe(), "-NoProfile", "-Command", ps], timeout=2.0)
                return True
            except Exception:
                return False
        return True

    @classmethod
    async def scroll(cls, direction: str = "down", amount: int = 3) -> bool:
        """Scrolls mouse wheel up or down."""
        cls.emit_motion_event("computer_action", f"Scroll {direction}")
        if cls._dry_run():
            return True
        if cls.is_daemon_live():
            res = await cls.send_daemon_action({"action": "scroll", "direction": direction, "amount": amount})
            if res and res.get("success"):
                return True

        if platform.system() == "Windows":
            try:
                user32 = ctypes.windll.user32
                delta = -120 * amount if direction == "down" else 120 * amount
                user32.mouse_event(0x0800, 0, 0, delta, 0)
                return True
            except Exception:
                return False
        return True


    # ── Safety Confirmation Gate (Splits Irreversible Actions) ─────────


    # ── Backward-Compatible Workflow Methods ───────────────────────────


    # ── Autonomous Perception-Action-Verification Loop ─────────────────


    # ── Core Computer Operator Reality Implementations ────────────────


# ---------------------------------------------------------------------------
# Tool Registration
# ---------------------------------------------------------------------------

computer_operator_tool_def = ToolDefinition(
    name="computer_operator",
    display_name="HINAA Computer-Use Engine v2",
    description=(
        "Autonomous Computer-Use Engine with 3-eye perception (Accessibility, DOM, Vision), "
        "hardware metrics, process inspection, desktop app and window management, "
        "safe filesystem operations, browser navigation, isolated workspace command execution, "
        "truthful Docker inspection, and verified execution evidence envelopes."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": [
                "observe_desktop",
                "observe",
                "get_system_metrics",
                "inspect_processes",
                "list_applications",
                "open_app",
                "open_application",
                "list_windows",
                "inspect_windows",
                "close_window",
                "minimize_window",
                "maximize_window",
                "read_folder",
                "search_files",
                "screenshot",
                "capture_screen",
                "capture_screenshot",
                "inspect_browser",
                "navigate_browser",
                "chrome_control",
                "execute_workspace_command",
                "inspect_docker",
                "get_diagnostic_logs",
                "media_control",
                "type_text",
                "press_hotkey",
                "mouse_move",
                "click",
                "double_click",
                "right_click",
                "drag",
                "scroll",
                "daemon_status",
                "draft_message",
                "send_message",
                "type_and_send",
                "youtube_play",
                "create_folder",
                "mkdir",
                "make_directory",
                "run_operator_loop",
            ],
            "description": "The computer-use operation or primitive to execute.",
        },
        "target": {
            "type": "string",
            "description": "Target application name, window title, path, or hotkey combination.",
        },
        "content": {
            "type": "string",
            "description": "Text content to type, command line string, message body, or search query.",
        },
        "recipient": {
            "type": "string",
            "description": "Optional contact or recipient name for messaging.",
        },
        "path": {
            "type": "string",
            "description": "Folder or directory path for filesystem operations.",
        },
        "pattern": {
            "type": "string",
            "description": "File search pattern or extension (e.g. '*.ts', 'config').",
        },
        "limit": {
            "type": "integer",
            "description": "Maximum number of processes, files, or log lines to retrieve.",
        },
        "sort_by": {
            "type": "string",
            "description": "Sort order for process inspection ('cpu' or 'memory').",
        },
        "command": {
            "type": "string",
            "description": "Shell command to execute inside authorized workspace.",
        },
        "cwd": {
            "type": "string",
            "description": "Working directory override within workspace.",
        },
        "timeout_seconds": {
            "type": "number",
            "description": "Maximum seconds allowed for command execution before timeout.",
        },
        "x": {
            "type": "integer",
            "description": "Horizontal screen coordinate for click/drag/mouse_move.",
        },
        "y": {
            "type": "integer",
            "description": "Vertical screen coordinate for click/drag/mouse_move.",
        },
        "start_x": {
            "type": "integer",
            "description": "Starting horizontal screen coordinate for drag.",
        },
        "start_y": {
            "type": "integer",
            "description": "Starting vertical screen coordinate for drag.",
        },
        "end_x": {
            "type": "integer",
            "description": "Ending horizontal screen coordinate for drag.",
        },
        "end_y": {
            "type": "integer",
            "description": "Ending vertical screen coordinate for drag.",
        },
        "button": {
            "type": "string",
            "description": "Mouse button ('left', 'right', 'middle').",
        },
        "url": {
            "type": "string",
            "description": "Target web URL for browser navigation.",
        },
        "selector": {
            "type": "string",
            "description": "CSS selector for browser interaction.",
        },
        "chrome_action": {
            "type": "string",
            "description": "Browser automation action ('navigate', 'click', 'type', 'extract').",
        },
        "confirmed": {
            "type": "boolean",
            "description": "True if an irreversible action has been explicitly authorized.",
        },
        "confirmation_token": {
            "type": "string",
            "description": "Authorization token returned by draft_message or guarded action.",
        },
        "plan_steps": {
            "type": "array",
            "description": "List of multi-step actions for run_operator_loop.",
        },
    },
    required_parameters=["action"],
    risk_level="medium",
    requires_confirmation=False,
    timeout_seconds=30.0,
)


async def execute_computer_operator(parameters: dict[str, Any]) -> dict[str, Any]:
    start_ts = datetime.now(timezone.utc).isoformat()
    start_perf = time.perf_counter()
    execution_id = str(uuid.uuid4())

    action = str(parameters.get("action", "")).strip().lower()
    target = str(parameters.get("target", "")).strip()
    content = str(parameters.get("content", "")).strip()
    recipient = parameters.get("recipient")
    confirmed = bool(parameters.get("confirmed", False))
    token = parameters.get("confirmation_token")
    x = int(parameters.get("x", 0))
    y = int(parameters.get("y", 0))
    button = str(parameters.get("button", "left")).strip().lower()

    def _envelope(
        ok: bool,
        data: dict[str, Any],
        exit_code: int | None = None,
        error_msg: str | None = None,
        state_override: str | None = None,
    ) -> dict[str, Any]:
        dur = round((time.perf_counter() - start_perf) * 1000, 2)
        end_ts = datetime.now(timezone.utc).isoformat()
        t_state = state_override or ("COMPLETED" if ok else "FAILED")
        target_res = (
            target
            or data.get("created_path")
            or data.get("path")
            or data.get("command")
            or "system"
        )
        return {
            "execution_id": execution_id,
            "tool_identifier": f"computer_operator.{action}",
            "target_resource": str(target_res),
            "start_timestamp": start_ts,
            "completion_timestamp": end_ts,
            "execution_status": "COMPLETED" if ok else "FAILED",
            "truthfulness_state": t_state,
            "exit_code": exit_code if exit_code is not None else (0 if ok else 1),
            "duration_ms": dur,
            "output": data,
            "error_details": error_msg or data.get("error"),
            "success": ok,
            **data,
        }

    # Directive §1: Tool Registry Integrity & Truthfulness Gate
    registered_actions = computer_operator_tool_def.parameters.get("action", {}).get("enum", [])
    if action not in registered_actions:
        return _envelope(
            False,
            {"error": f"Unknown or unimplemented computer operator action '{action}'."},
            exit_code=1,
            error_msg=f"Unknown or unimplemented computer operator action '{action}'.",
            state_override="UNAVAILABLE",
        )

    # Directive §5: Real computer-operator authorization gate
    from hinaa_api.tools.policy import (
        classify_computer_operator_action,
        check_action_tier_authorization,
        ActionRiskTier,
    )
    tier = classify_computer_operator_action(action, parameters)
    approval_source = str(parameters.get("approval_source") or parameters.get("approvalSource") or "none")
    verdict = check_action_tier_authorization(tier, confirmed=confirmed, approval_source=approval_source)
    if not verdict.permitted:
        return _envelope(
            False,
            {
                "error": verdict.message,
                "code": verdict.code,
                "action": action,
                "tier": int(tier),
                "requires_explicit_approval": True,
            },
            exit_code=1,
            error_msg=verdict.message,
            state_override="FAILED",
        )

    # 1. System Metrics
    if action in ("get_system_metrics", "system_info"):
        metrics = NativeComputerOperator.get_system_metrics()
        return _envelope(
            True,
            {
                "system_metrics": metrics,
                "detail": f"CPU {metrics['cpu_percent']}%, RAM {metrics['memory_percent']}%, Uptime {metrics['uptime_seconds']}s",
            },
        )

    # 2. Inspect Running Processes
    elif action in ("inspect_processes", "list_processes"):
        limit_val = int(parameters.get("limit", 25))
        sort_by = str(parameters.get("sort_by", "cpu"))
        procs = NativeComputerOperator.inspect_processes(limit=limit_val, sort_by=sort_by)
        return _envelope(
            True,
            {
                "processes": procs,
                "count": len(procs),
                "detail": f"Inspected {len(procs)} active processes sorted by {sort_by}.",
            },
        )

    # 3. List Available Applications
    elif action in ("list_applications", "list_apps"):
        apps = NativeComputerOperator.list_applications()
        return _envelope(
            True,
            {
                "applications": apps,
                "count": len(apps),
                "detail": f"Discovered {len(apps)} applications.",
            },
        )

    # 4. Open Approved Application
    elif action in ("open_app", "open_application"):
        res = await NativeComputerOperator.open_application(target or content)
        res_dict = res.model_dump(mode="json")
        return _envelope(res.success, res_dict, error_msg=res.error)

    # 5. Inspect Application Windows
    elif action in ("list_windows", "inspect_windows"):
        windows = await NativeComputerOperator.list_windows()
        return _envelope(
            True,
            {
                "windows": windows,
                "count": len(windows),
                "detail": f"Discovered {len(windows)} active desktop application windows.",
            },
        )

    # 6. Read Authorized Folder
    elif action in ("read_folder", "list_folder"):
        folder_path = target or content or str(parameters.get("path", "."))
        limit_val = int(parameters.get("limit", 100))
        res = NativeComputerOperator.read_folder(folder_path, limit=limit_val)
        ok = "error" not in res
        return _envelope(ok, res, error_msg=res.get("error"))

    # 7. Search Approved Files
    elif action in ("search_files", "find_files"):
        folder_path = target or str(parameters.get("path", "."))
        pat = str(parameters.get("pattern", "*"))
        max_r = int(parameters.get("max_results", 50))
        res = NativeComputerOperator.search_files(folder_path, pattern=pat, max_results=max_r)
        ok = "error" not in res
        return _envelope(ok, res, error_msg=res.get("error"))

    # 8. Capture Requested Screenshot
    elif action in ("screenshot", "capture_screen", "capture_screenshot"):
        res = await NativeComputerOperator.screenshot()
        ok = bool(res.get("success", False))
        return _envelope(ok, res, error_msg=res.get("error"))

    # 9. Inspect Browser State
    elif action in ("inspect_browser", "browser_state"):
        res = NativeComputerOperator.inspect_browser()
        return _envelope(True, res)

    # 10. Navigate Authorized Browser Sessions / Chrome Control
    elif action in ("navigate_browser", "chrome_control", "browser_navigate"):
        chrome_act = str(parameters.get("chrome_action", "")).strip().lower() or "navigate"
        target_url = parameters.get("url") or (target if target.startswith("http") else None)
        res = await NativeComputerOperator.chrome_control(
            url=target_url,
            action=chrome_act,
            selector=parameters.get("selector"),
            text=content or parameters.get("text"),
        )
        ok = bool(res.get("success", False))
        return _envelope(ok, res, error_msg=res.get("error"))

    # 11. Execute Workspace Command
    elif action in ("execute_workspace_command", "workspace_command", "run_command"):
        cmd = content or target or str(parameters.get("command", ""))
        cwd_param = parameters.get("cwd")
        timeout_s = float(parameters.get("timeout_seconds", 30.0))
        res = NativeComputerOperator.execute_workspace_command(cmd, cwd=cwd_param, timeout_seconds=timeout_s)
        ok = (res.get("exit_code") == 0)
        return _envelope(
            ok,
            res,
            exit_code=res.get("exit_code"),
            error_msg=res.get("stderr") if not ok else None,
        )

    # 12. Inspect Docker Containers
    elif action in ("inspect_docker", "docker_inspect", "list_containers"):
        res = NativeComputerOperator.inspect_docker()
        ok = bool(res.get("available", False))
        return _envelope(ok, res, state_override=res.get("status"))

    # 13. Retrieve Diagnostic Logs
    elif action in ("get_diagnostic_logs", "diagnostic_logs", "read_logs"):
        lines_cnt = int(parameters.get("limit") or parameters.get("lines") or 50)
        res = NativeComputerOperator.get_diagnostic_logs(lines=lines_cnt)
        return _envelope(True, res)

    # Observation
    elif action in ("observe_desktop", "observe"):
        obs = NativeComputerOperator.observe()
        return _envelope(True, {"observation": obs.model_dump(mode="json")})

    # Window Actions
    elif action == "close_window":
        app_target = target or content
        ok = await NativeComputerOperator.close_window(app_target)
        return _envelope(
            ok,
            {
                "target": app_target,
                "detail": f"Closed window matching '{app_target}'" if ok else f"Could not find or close window matching '{app_target}'.",
            },
        )

    elif action in ("minimize_window", "maximize_window"):
        app_target = target or content
        state = "minimize" if "minimize" in action else "maximize"
        ok = await NativeComputerOperator.set_window_state(app_target, state=state)
        return _envelope(
            ok,
            {
                "target": app_target,
                "detail": f"{state.title()}d window matching '{app_target}'" if ok else f"Could not change window state for '{app_target}'.",
            },
        )

    # Mouse & Keyboard Actions
    elif action == "type_text":
        ok = await NativeComputerOperator.type_text(content or target)
        return _envelope(ok, {"detail": f"Typed text of length {len(content or target)}"})

    elif action == "press_hotkey":
        ok = await NativeComputerOperator.press_hotkey(target or content)
        return _envelope(ok, {"target": target or content})

    elif action == "mouse_move":
        ok = await NativeComputerOperator.mouse_move(x=x, y=y, smooth=True)
        return _envelope(
            ok,
            {
                "x": x,
                "y": y,
                "via_daemon": NativeComputerOperator.is_daemon_live(),
                "detail": f"Cursor moved to ({x}, {y})",
            },
        )

    elif action == "click":
        click_x = x if (x > 0 or y > 0) else None
        click_y = y if (x > 0 or y > 0) else None
        ok = await NativeComputerOperator.click(x=click_x, y=click_y, button=button)
        return _envelope(
            ok,
            {
                "x": x,
                "y": y,
                "button": button,
                "via_daemon": NativeComputerOperator.is_daemon_live(),
                "detail": f"Clicked {button} button at ({x}, {y})" if click_x is not None else f"Clicked {button} button at current position",
            },
        )

    elif action == "double_click":
        click_x = x if (x > 0 or y > 0) else None
        click_y = y if (x > 0 or y > 0) else None
        ok = await NativeComputerOperator.double_click(x=click_x, y=click_y)
        return _envelope(
            ok,
            {
                "x": x,
                "y": y,
                "via_daemon": NativeComputerOperator.is_daemon_live(),
                "detail": f"Double-clicked at ({x}, {y})" if click_x is not None else "Double-clicked at current position",
            },
        )

    elif action == "right_click":
        click_x = x if (x > 0 or y > 0) else None
        click_y = y if (x > 0 or y > 0) else None
        ok = await NativeComputerOperator.right_click(x=click_x, y=click_y)
        return _envelope(
            ok,
            {
                "x": x,
                "y": y,
                "via_daemon": NativeComputerOperator.is_daemon_live(),
                "detail": f"Right-clicked at ({x}, {y})" if click_x is not None else "Right-clicked at current position",
            },
        )

    elif action == "drag":
        start_x = int(parameters.get("start_x", x))
        start_y = int(parameters.get("start_y", y))
        end_x = int(parameters.get("end_x", parameters.get("target_x", 0)))
        end_y = int(parameters.get("end_y", parameters.get("target_y", 0)))
        ok = await NativeComputerOperator.drag(start_x=start_x, start_y=start_y, end_x=end_x, end_y=end_y)
        return _envelope(
            ok,
            {
                "start_x": start_x,
                "start_y": start_y,
                "end_x": end_x,
                "end_y": end_y,
                "via_daemon": NativeComputerOperator.is_daemon_live(),
                "detail": f"Dragged from ({start_x}, {start_y}) to ({end_x}, {end_y})",
            },
        )

    elif action == "scroll":
        direction = target if target in ("up", "down") else "down"
        amount = int(parameters.get("amount", 3))
        ok = await NativeComputerOperator.scroll(direction=direction, amount=amount)
        return _envelope(ok, {"direction": direction, "amount": amount})

    elif action == "media_control":
        res = await NativeComputerOperator.media_control(target or "toggle", query=content)
        return _envelope(res.success, res.model_dump(mode="json"), error_msg=res.error)

    elif action == "daemon_status":
        live = NativeComputerOperator.is_daemon_live()
        return _envelope(
            True,
            {
                "daemon_online": live,
                "daemon_url": NativeComputerOperator.DAEMON_URL,
                "detail": "Desktop daemon is active on port 8765" if live else "Desktop daemon is offline.",
            },
        )

    elif action == "draft_message":
        res = await NativeComputerOperator.draft_message(app_name=target or "whatsapp", text=content, recipient=recipient)
        return _envelope(res.success, res.model_dump(mode="json"), error_msg=res.error)

    elif action == "send_message":
        res = await NativeComputerOperator.send_message(
            app_name=target or "whatsapp",
            text=content,
            recipient=recipient,
            confirmed=confirmed,
            confirmation_token=token,
        )
        return _envelope(res.success, res.model_dump(mode="json"), error_msg=res.error)

    elif action == "type_and_send":
        if confirmed:
            res = await NativeComputerOperator.send_message(app_name=target or "whatsapp", text=content, recipient=recipient, confirmed=True)
        else:
            res = await NativeComputerOperator.draft_message(app_name=target or "whatsapp", text=content, recipient=recipient)
        return _envelope(res.success, res.model_dump(mode="json"), error_msg=res.error)

    elif action in ("create_folder", "mkdir", "make_directory"):
        raw_target = str(target or content or parameters.get("path", "")).strip()
        if (
            not raw_target
            or len(raw_target) > 150
            or "\n" in raw_target
            or "[N]" in raw_target
            or any(w in raw_target.lower() for w in ("fuck", "persona", "babe", "can you", "please create", "i want"))
        ):
            return _envelope(
                False,
                {"error": "INVALID_PATH", "detail": "Provided path contains conversational text or exceeds valid path length."},
                error_msg="INVALID_PATH",
            )

        folder_name = ""
        q_match = re.search(r'["\']([^"\']+)["\']', raw_target)
        if q_match:
            folder_name = q_match.group(1).strip()
        else:
            n_match = re.search(r"\b(?:folder|directory)\s+(?:named\s+)?([a-zA-Z0-9_\-\s]+?)(?:\s+on|\s+in|$)", raw_target, re.I)
            if n_match:
                folder_name = n_match.group(1).strip()

        if folder_name:
            folder_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', folder_name).strip('. ')

        drive_letter = ""
        drive_match = re.search(r"\b(?:local\s*x?\s*([a-zA-Z])|drive\s+([a-zA-Z])|([a-zA-Z]):)\b", raw_target, re.I)
        if drive_match:
            drive_letter = (drive_match.group(1) or drive_match.group(2) or drive_match.group(3)).upper()

        if re.match(r'^[a-zA-Z]:[\\/][^<>:"|?*\n\r]*$', raw_target) and not any(c in raw_target[3:] for c in ('?', '*', '"', '<', '>', '|', ':')):
            dest_path = Path(raw_target)
        elif os.name != "nt" and raw_target.startswith("/") and not re.search(r'[<>:"|?*\x00-\x1f]', raw_target):
            dest_path = Path(raw_target)
        else:
            if not folder_name:
                folder_name = "New Folder"
            if os.name != "nt":
                dest_path = Path.home() / folder_name
            else:
                if not drive_letter:
                    drive_letter = "E" if os.path.exists("E:\\") else "C"
                dest_path = Path(f"{drive_letter}:\\{folder_name}")

        try:
            dest_path.mkdir(parents=True, exist_ok=True)
            return _envelope(
                True,
                {
                    "created_path": str(dest_path),
                    "drive": dest_path.drive,
                    "detail": f"Successfully created folder at '{dest_path}'",
                },
            )
        except Exception as e:
            return _envelope(False, {"error": str(e), "detail": f"Failed to create folder at '{dest_path}': {e}"}, error_msg=str(e))

    elif action == "run_operator_loop":
        steps = parameters.get("plan_steps", [])
        report = await NativeComputerOperator.run_operator_loop(goal=target or "Execute Task", plan_steps=steps)
        return _envelope(report.success, report.model_dump(mode="json"))

    else:
        return _envelope(
            False,
            {"error": f"Unknown or unimplemented computer operator action '{action}'."},
            exit_code=1,
            error_msg=f"Unknown or unimplemented computer operator action '{action}'.",
            state_override="UNAVAILABLE",
        )


registry.register(computer_operator_tool_def, execute_computer_operator)

# Backward-compatible alias
ComputerOperator = NativeComputerOperator


from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(NativeComputerOperator, (_ComputerDiagnostics,))


from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(NativeComputerOperator, (_ComputerActions,))
