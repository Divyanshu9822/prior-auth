import { expect, expectAccessible, signIn, test } from "./app";

test("the side menu shows where a person is, and collapses", async ({ page }) => {
  await signIn(page, "Marcus");
  const menu = page.getByRole("navigation", { name: "Main" });
  const here = menu.locator("[aria-current]");
  for (const name of ["Overview", "Work list", "Activity log", "Checklists"]) {
    await menu.getByRole("link", { name }).click();
    await expect(here).toHaveText(name);
  }
  await page.locator("main a").first().click();
  await expect(page).toHaveURL(/\/checklists\/./);
  await expect(here).toHaveText("Checklists");
  await page.goto("/work");
  await page.getByRole("link", { name: "Mary Sample" }).click();
  await expect(page).toHaveURL(/\/requests\/./);
  await expect(here).toHaveText("Work list");

  await page.getByRole("button", { name: "Collapse the menu" }).click();
  await expect(menu).toHaveJSProperty("offsetWidth", 40);
  await expectAccessible(page);
  await page.reload();
  await menu.getByRole("link", { name: "Overview" }).click();
  await expect(here).toHaveText("Overview");
  await page.getByRole("button", { name: "Open the menu" }).click();
  await expect(menu).toHaveJSProperty("offsetWidth", 184);
});

test("the account menu opens below its button", async ({ page }) => {
  await signIn(page, "Alex");
  await page.getByRole("button", { name: /^Account: Alex Demo/ }).click();
  await expect(page.getByText("alex.demo@demo.example").last()).toBeVisible();
  const [button, menu] = await Promise.all([
    page.getByRole("button", { name: /^Account: Alex Demo/ }).boundingBox(),
    page.locator("#account").boundingBox(),
  ]);
  expect(menu?.y).toBeGreaterThanOrEqual((button?.y ?? 0) + (button?.height ?? 0));
  await expectAccessible(page);
  await page.getByRole("button", { name: "Lock screen" }).click();
  await expect(page.getByText("Screen locked")).toBeVisible();
});
