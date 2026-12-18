"""Moved definitions; public import paths are preserved by hinaa_api.tools.browser_automation."""
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.tools.browser_automation")

async def browser_extract(params: _legacy.BrowserExtractParams) -> str:

    try:

        page = await _legacy._get_page()

        title = await page.title()

        url = page.url



        # Extract main text and scroll position

        meta = await page.evaluate('''() => {

            const bodyText = document.body ? document.body.innerText.substring(0, 3500) : "";

            return {

                scrollY: window.scrollY || 0,

                scrollMax: (document.documentElement ? document.documentElement.scrollHeight : 0) - window.innerHeight,

                text: bodyText

            };

        }''')



        # Extract interactable elements that are visible on screen

        elements = await page.evaluate('''() => {

            const selector = 'a, button, input, textarea, select, [role="button"], [role="link"], [role="searchbox"], [role="combobox"], [contenteditable="true"]';

            const els = Array.from(document.querySelectorAll(selector));

            return els

                .filter(e => {

                    const rect = e.getBoundingClientRect();

                    return rect.width > 0 && rect.height > 0 && window.getComputedStyle(e).visibility !== 'hidden';

                })

                .slice(0, 50)

                .map(e => ({

                    tag: e.tagName.toLowerCase(),

                    text: (e.innerText || e.getAttribute('aria-label') || e.getAttribute('placeholder') || e.getAttribute('title') || e.value || '').trim().replace(/\\s+/g, ' ').substring(0, 100),

                    id: e.id || '',

                    role: e.getAttribute('role') || '',

                    href: e.getAttribute('href') || ''

                }))

                .filter(e => e.text.length > 0 || e.id.length > 0);

        }''')



        scroll_info = f"Scroll Position: Y={meta.get('scrollY', 0)}px (Max: {max(0, meta.get('scrollMax', 0))}px)"

        summary = f"Current URL: {url}\nTitle: {title}\n{scroll_info}\n\nVisible Text:\n{meta.get('text', '')}\n\nInteractable Elements:\n"

        for i, el in enumerate(elements):

            extra = f" (ID: {el['id']})" if el['id'] else ""

            summary += f"[{i}] <{el['tag']}> {el['text']}{extra}\n"



        return summary

    except Exception as e:

        return f"Failed to extract page content: {str(e)}"


async def browser_click(params: _legacy.BrowserClickParams) -> str:

    try:

        page = await _legacy._get_page()

        target = params.selector.strip()

        locator = None



        if target.startswith("#") or target.startswith(".") or "=" in target or "[" in target:

            locator = page.locator(target).first

        else:

            # Try text locator first

            text_loc = page.get_by_text(target, exact=False).first

            if await text_loc.count() > 0:

                locator = text_loc

            else:

                # Try role/button locator

                role_loc = page.get_by_role("button", name=target).first

                if await role_loc.count() > 0:

                    locator = role_loc

                else:

                    locator = page.locator(f"text={target}").first



        try:

            await locator.click(timeout=4000)

        except Exception:

            await locator.click(timeout=3000, force=True)



        try:

            await page.wait_for_load_state("domcontentloaded", timeout=2500)

        except Exception:

            pass



        return f"Successfully clicked element matching '{params.selector}'."

    except Exception as e:

        return f"Failed to click element '{params.selector}': {str(e)}"


async def browser_type(params: _legacy.BrowserTypeParams) -> str:

    try:

        page = await _legacy._get_page()

        target = params.selector.strip()

        locator = None



        if target.startswith("#") or target.startswith(".") or "=" in target or "[" in target:

            locator = page.locator(target).first

        else:

            role_loc = page.get_by_role("textbox", name=target).first

            if await role_loc.count() > 0:

                locator = role_loc

            else:

                placeholder_loc = page.get_by_placeholder(target).first

                if await placeholder_loc.count() > 0:

                    locator = placeholder_loc

                else:

                    input_loc = page.locator(f"input[name*='{target}'], input[id*='{target}'], textarea[id*='{target}']").first

                    if await input_loc.count() > 0:

                        locator = input_loc

                    else:

                        locator = page.locator(f"text={target}").first



        await locator.fill(params.text)

        if params.submit:

            await locator.press("Enter")

            try:

                await page.wait_for_load_state("domcontentloaded", timeout=2500)

            except Exception:

                pass



        return f"Successfully typed '{params.text}' into '{params.selector}'."

    except Exception as e:

        return f"Failed to type: {str(e)}"
