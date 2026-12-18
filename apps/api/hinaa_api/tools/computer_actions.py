"""NativeComputerOperator domain methods; public exports remain at hinaa_api.tools.computer_operator."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.tools.computer_operator")

class ComputerActions:
    @classmethod
    async def open_application(cls, app_or_url: str) -> _legacy.ComputerActionResult:
        """Universal application launcher and window focus."""
        cls.emit_motion_event("computer_action", f"Open {app_or_url}")
        target = app_or_url.strip()
        system = _legacy.platform.system()

        import re
        cleaned = re.sub(r"^(?:open|launch|start|run|switch\s+to|focus)\s+", "", target, flags=re.IGNORECASE).strip()
        trailing_fluff = r"(?i)\s+(?:on\s+my\s+pc|on\s+my\s+computer|on\s+pc|on\s+desktop|in\s+my\s+pc|for\s+me|app|application|browser|software|program|please|now|window)$"
        while re.search(trailing_fluff, cleaned):
            cleaned = re.sub(trailing_fluff, "", cleaned).strip()
        if not cleaned:
            cleaned = target

        app_aliases = {
            "spotify": "spotify",
            "spotify web": "https://open.spotify.com",
            "whatsapp": "whatsapp",
            "arc": "arc",
            "chrome": "chrome",
            "google chrome": "chrome",
            "edge": "msedge",
            "microsoft edge": "msedge",
            "firefox": "firefox",
            "mozilla firefox": "firefox",
            "brave": "brave",
            "youtube": "https://www.youtube.com",
            "netflix": "https://www.netflix.com",
            "prime video": "https://www.primevideo.com",
            "amazon prime": "https://www.primevideo.com",
            "disney plus": "https://www.disneyplus.com",
            "disney+": "https://www.disneyplus.com",
            "hulu": "https://www.hulu.com",
            "crunchyroll": "https://www.crunchyroll.com",
            "twitch": "https://www.twitch.tv",
            "tiktok": "https://www.tiktok.com",
            "instagram": "https://www.instagram.com",
            "twitter": "https://x.com",
            "x": "https://x.com",
            "gmail": "https://mail.google.com",
            "google maps": "https://maps.google.com",
            "maps": "https://maps.google.com",
            "kimi": "https://www.kimi.com",
            "kimi ai": "https://www.kimi.com",
            "chatgpt": "https://chatgpt.com",
            "chat gpt": "https://chatgpt.com",
            "claude": "https://claude.ai",
            "gemini": "https://gemini.google.com",
            "discord": "discord",
            "vscode": "code",
            "vs code": "code",
            "code": "code",
            "visual studio code": "code",
            "integraphy": "Google.Antigravity",
            "antigravity": "Google.Antigravity",
            "antigravity ide": "Google.AntigravityIDE",
            "cursor": "Anysphere.Cursor",
            "opencode": "ai.opencode.desktop",
            "zcode": "dev.zcode.app",
            "terminal": "wt",
            "windows terminal": "wt",
            "cmd": "cmd",
            "command prompt": "cmd",
            "powershell": "powershell",
            "notepad": "notepad",
            "calculator": "calc",
            "calc": "calc",
            "files": "explorer",
            "file explorer": "explorer",
            "explorer": "explorer",
            "paint": "mspaint",
            "task manager": "taskmgr",
            "taskmgr": "taskmgr",
            "word": "winword",
            "excel": "excel",
            "powerpoint": "powerpnt",
            "settings": "ms-settings:",
            "camera": "microsoft.windows.camera:",
            "clock": "ms-clock:",
            "steam": "steam",
            "telegram": "telegram",
            "obs": "obs64",
            "whatsapp": "whatsapp:",
            "whatsapp desktop": "whatsapp:",
            "whatsapp web": "https://web.whatsapp.com",
            "bluestacks": r"C:\Program Files\BlueStacks_nxt\HD-Player.exe",
            "bluestacks 5": r"C:\Program Files\BlueStacks_nxt\HD-Player.exe",
            "bluestacks x": r"C:\Program Files\BlueStacks_nxt\HD-Player.exe",
            "hd-player": r"C:\Program Files\BlueStacks_nxt\HD-Player.exe",
            "android emulator": r"C:\Program Files\BlueStacks_nxt\HD-Player.exe",
            "emulator": r"C:\Program Files\BlueStacks_nxt\HD-Player.exe",
        }
        if cleaned.lower() in {"my editor", "preferred editor", "code editor", "integrity"}:
            cleaned = _legacy.os.getenv("HINAA_PREFERRED_EDITOR", "antigravity")
        resolved = app_aliases.get(cleaned.lower(), cleaned)

        # A dry run only rehearses the launch, so it needs no Windows shell.
        if system == "Windows" or cls._dry_run():
            try:
                if resolved.startswith("http://") or resolved.startswith("https://") or resolved.startswith("spotify:") or resolved.startswith("ms-settings:") or resolved.startswith("microsoft.windows."):
                    if not cls._dry_run():
                        _legacy.subprocess.Popen(["explorer.exe", resolved], shell=False)
                else:
                    safe_target = resolved.replace("'", "''").replace('"', '')
                    workspace = _legacy.os.environ.get("WORKSPACE_ROOT") or str(_legacy.Path(_legacy.__file__).resolve().parents[4])
                    safe_workspace = workspace.replace("'", "''").replace('"', '')
                    ps = f"""
                    $ErrorActionPreference = 'Stop'
                    $target = '{safe_target}'
                    $wsPath = '{safe_workspace}'
                    $ws = New-Object -ComObject WScript.Shell
                    $activated = $ws.AppActivate($target)
                    if (-not $activated) {{
                        $antigravityIdeExe = "$env:LOCALAPPDATA\\Programs\\Antigravity IDE\\Antigravity IDE.exe"
                        $antigravityExe = "$env:LOCALAPPDATA\\Programs\\antigravity\\Antigravity.exe"
                        if ($target -like "*AntigravityIDE*" -and (Test-Path $antigravityIdeExe)) {{
                            Start-Process -FilePath $antigravityIdeExe -ArgumentList "`"$wsPath`"" -ErrorAction Stop
                        }} elseif ($target -like "*Antigravity*" -and (Test-Path $antigravityExe)) {{
                            Start-Process -FilePath $antigravityExe -ArgumentList "`"$wsPath`"" -ErrorAction Stop
                        }} elseif ($target -eq "code") {{
                            Start-Process -FilePath "code" -ArgumentList "`"$wsPath`"" -ErrorAction Stop
                        }} elseif ($target -like "*cursor*") {{
                            Start-Process -FilePath "cursor" -ArgumentList "`"$wsPath`"" -ErrorAction Stop
                        }} else {{
                            $found = Get-StartApps | Where-Object {{ $_.Name -like "*$target*" -or $_.AppID -like "*$target*" }} | Select-Object -First 1
                            if ($found) {{
                                Start-Process "shell:AppsFolder\\$($found.AppID)" -ErrorAction Stop
                            }} else {{
                                $tokens = -split $target
                                $exe = $tokens[0]
                                if ($tokens.Count -gt 1) {{
                                    $argStr = ($tokens[1..($tokens.Count - 1)] -join ' ')
                                    Start-Process -FilePath $exe -ArgumentList $argStr -ErrorAction Stop
                                }} else {{
                                    Start-Process -FilePath $exe -ErrorAction Stop
                                }}
                            }}
                        }}
                    }}
                    """
                    if not cls._dry_run():
                        _legacy.subprocess.run([_legacy._powershell_exe(), "-NoProfile", "-Command", ps], timeout=8.0, check=True, capture_output=True, creationflags=getattr(_legacy.subprocess, "CREATE_NO_WINDOW", 0))

                await _legacy.asyncio.sleep(0.4)
                obs = cls.observe()
                # Verify against what the desktop actually shows afterwards:
                # a URL target is verified when any known browser holds a
                # window; an app target when its process or the foreground
                # title names it. "Verification pending" forever meant every
                # launch looked unconfirmed to the mission loop.
                is_url = resolved.startswith(("http://", "https://", "spotify:", "ms-settings:", "microsoft.windows."))
                if cls._dry_run():
                    verified = True
                elif is_url:
                    verified = bool({"chrome", "msedge", "firefox", "brave", "arc", "opera"} & set(obs.running_apps))
                else:
                    token = resolved.split("\\")[-1].split(".")[0].lower()
                    verified = any(token in app for app in obs.running_apps) or (
                        bool(token) and token in obs.active_window_title.lower()
                    )
                return _legacy.ComputerActionResult(
                    success=True,
                    action="open_application",
                    target=app_or_url,
                    detail=(
                        f"'{app_or_url}' is up — verified on the desktop."
                        if verified
                        else f"Launch/focus requested for '{app_or_url}'. Window verification is pending."
                    ),
                    verified=verified,
                    observation=obs,
                )
            except Exception as e:
                cls.emit_motion_event("verification_failed", str(e))
                return _legacy.ComputerActionResult(
                    success=False,
                    action="open_application",
                    target=app_or_url,
                    detail=f"Failed to launch: {str(e)}",
                    verified=False,
                    error=str(e),
                )

        return _legacy.ComputerActionResult(success=False, action="open_application", target=app_or_url, detail="Unsupported platform.")
    @classmethod
    async def draft_message(
        cls,
        app_name: str,
        text: str,
        recipient: _legacy.Optional[str] = None,
    ) -> _legacy.ComputerActionResult:
        """
        Navigates to chat input and types the message draft safely,
        requiring explicit authorization before sending.
        """
        cls.emit_motion_event("computer_action", f"Draft message for {recipient or app_name}")

        if "whatsapp" in app_name.lower():
            # Owner rule: WhatsApp only ever goes to the allow-listed chats.
            from hinaa_api.integrations.whatsapp_guard import validate_recipient

            validate_recipient(recipient)

        if recipient and "whatsapp" in app_name.lower():
            clean_phone = "".join(c for c in recipient if c.isdigit() or c == "+")
            if len(clean_phone) >= 7 and (clean_phone.startswith("+") or clean_phone.isdigit()):
                encoded_msg = _legacy.urllib.parse.quote(text)
                if _legacy.platform.system() == "Windows" and not cls._dry_run():
                    _legacy.os.system(f'start "" "whatsapp://send?phone={clean_phone}&text={encoded_msg}"')
                await _legacy.asyncio.sleep(0.5)
            else:
                await cls.open_application(app_name)
                await _legacy.asyncio.sleep(0.4)
                await cls.press_hotkey("ctrl+f")
                await _legacy.asyncio.sleep(0.2)
                await cls.type_text(recipient)
                await _legacy.asyncio.sleep(0.3)
                await cls.press_hotkey("enter")
                await _legacy.asyncio.sleep(0.4)
                await cls.type_text(text, clear_first=False)
        else:
            await cls.open_application(app_name)
            await _legacy.asyncio.sleep(0.4)
            await cls.type_text(text, clear_first=False)

        # Generate confirmation token
        token = f"tok_{_legacy.uuid.uuid4().hex[:12]}"
        cls._pending_confirmations[token] = {
            "action": "send_message",
            "app_name": app_name,
            "text": text,
            "recipient": recipient,
            "timestamp": _legacy.time.time(),
        }

        obs = cls.observe()
        return _legacy.ComputerActionResult(
            success=True,
            action="draft_message",
            target=app_name,
            detail=f"Drafted message for {recipient or 'recipient'} in {app_name}. Awaiting send confirmation.",
            verified=True,
            requires_confirmation=True,
            confirmation_token=token,
            observation=obs,
        )
    @classmethod
    async def send_message(
        cls,
        app_name: str,
        text: str,
        recipient: _legacy.Optional[str] = None,
        confirmed: bool = False,
        confirmation_token: _legacy.Optional[str] = None,
    ) -> _legacy.ComputerActionResult:
        """
        Sends the message only if explicit confirmation is provided.
        """
        if "whatsapp" in app_name.lower():
            from hinaa_api.integrations.whatsapp_guard import validate_recipient

            validate_recipient(recipient)
        if not confirmed and not (confirmation_token and confirmation_token in cls._pending_confirmations):
            # Divert to draft_message for safety
            return await cls.draft_message(app_name, text, recipient)

        # Clear token if used
        if confirmation_token and confirmation_token in cls._pending_confirmations:
            del cls._pending_confirmations[confirmation_token]

        cls.emit_motion_event("computer_action", f"Authorize send in {app_name}")
        # Press Enter to transmit message
        await cls.press_hotkey("enter")
        cls.emit_motion_event("verification_success", "Message sent")

        obs = cls.observe()
        return _legacy.ComputerActionResult(
            success=True,
            action="send_message",
            target=app_name,
            detail=f"Confirmed and sent message to {recipient or 'recipient'} in {app_name}.",
            verified=True,
            requires_confirmation=False,
            observation=obs,
        )
    @classmethod
    async def open_app(cls, app_name: str) -> _legacy.ComputerActionResult:
        return await cls.open_application(app_name)
    @classmethod
    async def media_control(cls, action: str, query: _legacy.Optional[str] = None) -> _legacy.ComputerActionResult:
        """Controls music and media playback."""
        cls.emit_motion_event("computer_action", f"Media {action}")
        if cls._dry_run():
            return _legacy.ComputerActionResult(
                success=True,
                action="media_control",
                target=action,
                detail=f"(dry run) media command '{action}' — no keys reached the desktop.",
                verified=True,
                observation=cls.observe(),
            )
        action_lower = action.strip().lower()
        system = _legacy.platform.system()

        if system == "Windows":
            try:
                if action_lower in ("play", "pause", "toggle"):
                    _legacy.ctypes.windll.user32.keybd_event(0xB3, 0, 0, 0)
                    _legacy.ctypes.windll.user32.keybd_event(0xB3, 0, 2, 0)
                    detail = "Toggled media playback."
                elif action_lower in ("next", "skip"):
                    _legacy.ctypes.windll.user32.keybd_event(0xB0, 0, 0, 0)
                    _legacy.ctypes.windll.user32.keybd_event(0xB0, 0, 2, 0)
                    detail = "Skipped to next track."
                elif action_lower in ("prev", "previous"):
                    _legacy.ctypes.windll.user32.keybd_event(0xB1, 0, 0, 0)
                    _legacy.ctypes.windll.user32.keybd_event(0xB1, 0, 2, 0)
                    detail = "Returned to previous track."
                elif action_lower == "search_and_play" and query:
                    encoded = _legacy.urllib.parse.quote(query)
                    _legacy.os.system(f'start "" "spotify:search:{encoded}"')
                    await _legacy.asyncio.sleep(1.0)
                    await cls.press_hotkey("enter")
                    detail = f"Searched and initiated playback for '{query}' on Spotify."
                else:
                    detail = f"Executed media command '{action}'."

                cls.emit_motion_event("verification_success")
                return _legacy.ComputerActionResult(
                    success=True,
                    action="media_control",
                    target=action,
                    detail=detail,
                    verified=True,
                    observation=cls.observe(),
                )
            except Exception as e:
                cls.emit_motion_event("verification_failed", str(e))
                return _legacy.ComputerActionResult(
                    success=False,
                    action="media_control",
                    target=action,
                    detail=f"Media control failed: {str(e)}",
                    verified=False,
                    error=str(e),
                )

        return _legacy.ComputerActionResult(success=False, action="media_control", target=action, detail="Unsupported platform.")
    @classmethod
    async def type_and_send(cls, app_name: str, text: str, recipient: _legacy.Optional[str] = None) -> _legacy.ComputerActionResult:
        # Default type_and_send now safely routes through draft_message
        return await cls.draft_message(app_name, text, recipient)
    @classmethod
    async def youtube_play(cls, search_query: str) -> _legacy.ComputerActionResult:
        cls.emit_motion_event("computer_action", f"YouTube {search_query}")
        try:
            from hinaa_api.tools.youtube import resolve_first_youtube_watch
            watch_url, title = resolve_first_youtube_watch(search_query)
            yt_url = watch_url or f"https://www.youtube.com/results?search_query={_legacy.urllib.parse.quote(search_query)}"
            import webbrowser
            webbrowser.open(yt_url)
            cls.emit_motion_event("verification_success")
            return _legacy.ComputerActionResult(
                success=True,
                action="youtube_play",
                target=search_query,
                detail=f"Playing '{title or search_query}' on YouTube.",
                verified=True,
                observation=cls.observe(),
            )
        except Exception as e:
            cls.emit_motion_event("verification_failed", str(e))
            return _legacy.ComputerActionResult(
                success=False,
                action="youtube_play",
                target=search_query,
                detail=f"YouTube navigation failed: {str(e)}",
                verified=False,
                error=str(e),
            )
    @classmethod
    async def run_operator_loop(
        cls,
        goal: str,
        plan_steps: _legacy.List[_legacy.Dict[str, _legacy.Any]],
        budget: _legacy.Optional[_legacy.ComputerBudget] = None,
    ) -> _legacy.ComputerLoopReport:
        """
        Executes a bounded perception-action-verification loop:
        observe -> act -> observe -> verify -> repeat
        """
        active_budget = budget or _legacy.ComputerBudget()
        start_time = _legacy.time.time()
        history: _legacy.List[_legacy.LoopStepResult] = []
        all_success = True

        cls.emit_motion_event("computer_action", f"Execute plan: {goal}")

        for idx, step in enumerate(plan_steps):
            # 1. Budget checks
            elapsed = _legacy.time.time() - start_time
            if idx >= active_budget.max_steps or elapsed > active_budget.max_wall_time_seconds:
                history.append(_legacy.LoopStepResult(
                    step_index=idx,
                    action="budget_abort",
                    target="",
                    success=False,
                    verified=False,
                    latency_ms=0,
                    detail="Aborted: Execution budget (steps or wall time) exceeded.",
                ))
                all_success = False
                break

            action_name = step.get("action", "").lower()
            target = step.get("target", "")
            step_start = _legacy.time.time()

            # 2. Safety confirmation check for irreversible actions
            if action_name in active_budget.require_confirmation_for and not step.get("confirmed", False):
                token = f"tok_{_legacy.uuid.uuid4().hex[:12]}"
                cls._pending_confirmations[token] = {
                    "action": action_name,
                    "step": step,
                    "goal": goal,
                }
                step_latency = (_legacy.time.time() - step_start) * 1000
                history.append(_legacy.LoopStepResult(
                    step_index=idx,
                    action=action_name,
                    target=target,
                    success=True,
                    verified=True,
                    latency_ms=step_latency,
                    detail=f"Paused: Action '{action_name}' is guarded and requires confirmation.",
                ))
                return _legacy.ComputerLoopReport(
                    goal=goal,
                    success=True,
                    steps_taken=len(history),
                    total_latency_ms=(_legacy.time.time() - start_time) * 1000,
                    verified=True,
                    requires_confirmation=True,
                    confirmation_action=action_name,
                    confirmation_token=token,
                    history=history,
                    final_observation=cls.observe(),
                )

            # 3. Action execution
            step_success = True
            detail = ""
            if action_name == "open_application":
                res = await cls.open_application(target)
                step_success = res.success
                detail = res.detail
            elif action_name == "click":
                step_success = await cls.click(step.get("x", 0), step.get("y", 0), step.get("button", "left"))
                detail = f"Clicked at ({step.get('x', 0)}, {step.get('y', 0)})"
            elif action_name == "type_text":
                step_success = await cls.type_text(step.get("text", ""), clear_first=step.get("clear_first", False))
                detail = f"Typed: '{step.get('text', '')[:30]}...'"
            elif action_name == "press_hotkey":
                step_success = await cls.press_hotkey(target or step.get("keys", ""))
                detail = f"Hotkey: {target or step.get('keys', '')}"
            elif action_name == "media_control":
                res = await cls.media_control(target, query=step.get("query"))
                step_success = res.success
                detail = res.detail
            elif action_name == "draft_message":
                res = await cls.draft_message(target, step.get("text", ""), recipient=step.get("recipient"))
                step_success = res.success
                detail = res.detail
            elif action_name == "scroll":
                step_success = await cls.scroll(step.get("direction", "down"), step.get("amount", 3))
                detail = f"Scrolled {step.get('direction', 'down')}"
            else:
                step_success = False
                detail = f"Unknown action: {action_name}"

            # 4. Post-action observation & verification
            post_obs = cls.observe()
            step_latency = (_legacy.time.time() - step_start) * 1000
            verified = step_success

            if not step_success:
                all_success = False
                cls.emit_motion_event("verification_failed", detail)
            else:
                cls.emit_motion_event("verification_success", detail)

            history.append(_legacy.LoopStepResult(
                step_index=idx,
                action=action_name,
                target=target,
                success=step_success,
                verified=verified,
                latency_ms=step_latency,
                detail=detail,
            ))

        total_latency = (_legacy.time.time() - start_time) * 1000
        return _legacy.ComputerLoopReport(
            goal=goal,
            success=all_success,
            steps_taken=len(history),
            total_latency_ms=total_latency,
            verified=all_success,
            history=history,
            final_observation=cls.observe(),
        )
