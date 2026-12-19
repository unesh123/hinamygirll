import { test, expect } from "@playwright/test";

test("capabilities shows measured evidence and stays usable on this screen", async ({ page }) => {
  await page.goto("/capabilities");
  await expect(page.getByRole("heading", {name:"What Hina can do"})).toBeVisible();
  await expect(page.getByRole("heading", {name:/Tool evidence/})).toContainText(/registered/);
  await expect(page.getByText(/Model fact extraction:/)).toBeVisible();
  const search = page.getByRole("searchbox", {name:"Find a tool"});
  await search.fill("file_read");
  await expect(page.locator(".capabilities-tools article")).toHaveCount(1);
  await expect(page.locator(".capabilities-tools article")).toContainText("file_read");
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
});
