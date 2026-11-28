"""Browser Automation via Accessibility Tree (Workstream G3).

Operates real Playwright browser instances without fragile pixel coordinates:
- Captures full ARIA accessibility tree (page.aria_snapshot())
- Automatically numbers interactive elements ([1], [2], [3]...)
- Executes actions via element number, ARIA role + accessible name, or text/CSS selector
- Captures console logs, console errors, and failed network requests (HTTP 4xx/5xx and transport errors)
"""
from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

logger = logging.getLogger("hinaa.tools.browser_accessibility")

INTERACTIVE_ROLES = {
    "button",
    "link",
    "textbox",
    "searchbox",
    "combobox",
    "checkbox",
    "radio",
    "tab",
    "menuitem",
    "switch",
    "option",
    "spinbutton",
    "slider",
}


def parse_aria_interactive_elements(aria_snapshot: str) -> list[dict[str, Any]]:
    """Parse ARIA YAML snapshot into numbered interactive elements."""
    elements: list[dict[str, Any]] = []
    idx = 1

    # Pattern matches lines like:
    # - button "Submit Order"
    # - link "Help & Docs":
    # - textbox "Username":
    # - heading "Dashboard" [level=1]
    line_pattern = re.compile(
        r"^\s*-\s+([a-zA-Z0-9_\-]+)(?:\s+\"([^\"]*)\")?(?:\s+\[([^\]]*)\])?",
        re.MULTILINE,
    )

    for match in line_pattern.finditer(aria_snapshot):
        role = match.group(1).lower()
        name = match.group(2) or ""
        attrs = match.group(3) or ""

        # Include interactive elements or headings with clear semantic identity
        if role in INTERACTIVE_ROLES or (role == "heading" and name):
            formatted = f"[{idx}] {role}"
            if name:
                formatted += f' "{name}"'
            if attrs:
                formatted += f" [{attrs}]"

            elements.append({
                "id": idx,
                "role": role,
                "name": name,
                "attributes": attrs,
                "formatted": formatted,
            })
            idx += 1

    return elements


def _execute_sync_browser(
    url: str,
    action: str = "snapshot",
    element_id: int | None = None,
    role: str = "",
    name: str = "",
    text: str = "",
    selector: str = "",
    key: str = "",
    timeout_ms: int = 15000,
    screenshot_dir: Path | None = None,
) -> dict[str, Any]:
    """Synchronous worker executed in worker thread for Playwright safety."""
    console_logs: list[dict[str, str]] = []
    console_errors: list[str] = []
    failed_requests: list[dict[str, Any]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        # Listeners for observability
        page.on(
            "console",
            lambda msg: (
                console_logs.append({"type": msg.type, "text": msg.text}),
                console_errors.append(msg.text) if msg.type == "error" else None,
            ),
        )
        page.on(
            "requestfailed",
            lambda req: failed_requests.append({
                "url": req.url,
                "method": req.method,
                "error": req.failure or "connection_failed",
            }),
        )
        page.on(
            "response",
            lambda resp: (
                failed_requests.append({
                    "url": resp.url,
                    "status": resp.status,
                    "status_text": resp.status_text,
                })
                if resp.status >= 400
                else None
            ),
        )

        try:
            # 1. Navigation
            target_url = url.strip()
            if not target_url.startswith(("http://", "https://", "file://", "data:")):
                target_url = "http://" + target_url

            page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(500)

            # Extract initial ARIA snapshot & interactive elements
            initial_snapshot = page.aria_snapshot()
            interactive = parse_aria_interactive_elements(initial_snapshot)

            action_result = "navigated"

            # 2. Action execution
            act = (action or "snapshot").lower()
            if act in ("click", "press"):
                target_locator = None

                # Locate by element number from snapshot
                if element_id is not None and 1 <= element_id <= len(interactive):
                    elem = interactive[element_id - 1]
                    if elem["name"]:
                        target_locator = page.get_by_role(elem["role"], name=elem["name"]).first
                    else:
                        target_locator = page.get_by_role(elem["role"]).first

                # Locate by role + name
                elif role:
                    if name:
                        target_locator = page.get_by_role(role, name=name).first
                    else:
                        target_locator = page.get_by_role(role).first

                # Locate by visible text
                elif text:
                    target_locator = page.get_by_text(text).first

                # Locate by CSS selector
                elif selector:
                    target_locator = page.locator(selector).first

                if target_locator:
                    target_locator.click(timeout=timeout_ms)
                    page.wait_for_timeout(500)
                    action_result = f"clicked {role or selector or text or f'element #{element_id}'}"
                else:
                    return {
                        "ok": False,
                        "error": "Target element for click action could not be resolved from parameters.",
                        "interactive_elements": [e["formatted"] for e in interactive],
                    }

            elif act in ("type", "fill"):
                target_locator = None
                if element_id is not None and 1 <= element_id <= len(interactive):
                    elem = interactive[element_id - 1]
                    if elem["name"]:
                        target_locator = page.get_by_role(elem["role"], name=elem["name"]).first
                    else:
                        target_locator = page.get_by_role(elem["role"]).first
                elif role:
                    target_locator = page.get_by_role(role, name=name).first if name else page.get_by_role(role).first
                elif selector:
                    target_locator = page.locator(selector).first

                if target_locator:
                    target_locator.fill(text or "", timeout=timeout_ms)
                    page.wait_for_timeout(300)
                    action_result = f"filled text into target"
                else:
                    return {
                        "ok": False,
                        "error": "Target input element could not be resolved.",
                        "interactive_elements": [e["formatted"] for e in interactive],
                    }

            elif act == "press_key":
                page.keyboard.press(key or "Enter")
                page.wait_for_timeout(300)
                action_result = f"pressed key '{key or 'Enter'}'"

            # 3. Post-action snapshot
            final_snapshot = page.aria_snapshot()
            final_interactive = parse_aria_interactive_elements(final_snapshot)
            title = page.title()
            final_url = page.url

            # Capture screenshot if requested
            screenshot_path_str = None
            if screenshot_dir:
                screenshot_dir.mkdir(parents=True, exist_ok=True)
                sc_path = screenshot_dir / "browser_snapshot.png"
                page.screenshot(path=str(sc_path))
                screenshot_path_str = str(sc_path)

            browser.close()

            formatted_list = [e["formatted"] for e in final_interactive]
            return {
                "ok": True,
                "url": final_url,
                "title": title,
                "action": act,
                "action_result": action_result,
                "aria_snapshot": final_snapshot[:10000],
                "interactive_elements": formatted_list[:50],
                "total_interactive_count": len(final_interactive),
                "console_errors": console_errors[:20],
                "failed_requests": failed_requests[:20],
                "screenshot": screenshot_path_str,
            }

        except Exception as exc:
            logger.error("Browser action error: %s", exc)
            try:
                browser.close()
            except Exception:
                pass
            return {
                "ok": False,
                "error": str(exc),
                "console_errors": console_errors,
                "failed_requests": failed_requests,
            }


async def handle_browser_accessibility(
    url: str,
    action: str = "snapshot",
    element_id: int | None = None,
    role: str = "",
    name: str = "",
    text: str = "",
    selector: str = "",
    key: str = "",
    screenshot: bool = False,
) -> dict[str, Any]:
    """Asynchronous entrypoint executing browser accessibility tree action safely in thread."""
    from hinaa_api.agent.react_runner import get_workspace_root

    sc_dir = Path(get_workspace_root()) / ".hina" / "qa_snapshots" if screenshot else None

    return await asyncio.to_thread(
        _execute_sync_browser,
        url=url,
        action=action,
        element_id=element_id,
        role=role,
        name=name,
        text=text,
        selector=selector,
        key=key,
        screenshot_dir=sc_dir,
    )
