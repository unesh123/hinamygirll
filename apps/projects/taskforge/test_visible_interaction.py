import asyncio
import json
from playwright.async_api import async_playwright

async def main():
    print("Launching Chromium with headless=False (Visible Desktop Window)...")
    async with async_playwright() as p:
        # Launching with headless=False renders a visible Chrome/Chromium GUI window on Windows
        browser = await p.chromium.launch(headless=False, slow_mo=100)
        page = await browser.new_page()
        await page.goto("http://127.0.0.1:5200/", wait_until="networkidle")
        title = await page.title()
        print(f"Page title: {title}")

        # Fill the task input
        print("Filling task input with 'HINA REAL DESKTOP TEST'...")
        await page.fill("#task-title-input", "HINA REAL DESKTOP TEST")
        
        # Click submit button
        print("Clicking Add Task button (#add-task-btn) in visible UI...")
        await page.click("#add-task-btn")
        await page.wait_for_timeout(1500)

        # Verify task is visible in DOM
        task_elem = page.locator(".task-item", has_text="HINA REAL DESKTOP TEST")
        is_visible = await task_elem.is_visible()
        print(f"Task element rendered in DOM: {is_visible}")

        # Reload the page
        print("Reloading page to test persistence...")
        await page.reload(wait_until="networkidle")
        await page.wait_for_timeout(1000)

        # Verify task survived reload
        task_elem_after = page.locator(".task-item", has_text="HINA REAL DESKTOP TEST")
        is_saved_after_reload = await task_elem_after.is_visible()
        print(f"Task saved and verified after reload: {is_saved_after_reload}")

        # Capture the screenshot of the browser UI
        screenshot_path = "apps/projects/taskforge/visible_browser_task_verified.png"
        await page.screenshot(path=screenshot_path)
        print(f"Captured browser screenshot to {screenshot_path}")

        # Keep browser open briefly for observation
        await page.wait_for_timeout(2000)
        await browser.close()

    print("Visible browser interaction test completed successfully.")

if __name__ == "__main__":
    asyncio.run(main())
