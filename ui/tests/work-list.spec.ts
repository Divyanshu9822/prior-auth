import { expect, expectAccessible, signIn, test } from "./app";

test("a specialist sees their own work, most urgent first", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await expect(page.getByLabel("Only mine")).toBeChecked();
  await expectAccessible(page);
  await page.getByLabel("Only mine").uncheck();
  await expect(page.getByRole("row").nth(1)).toContainText("Approval ends too early");
  await expect(page.getByRole("cell", { name: "Dana Demo" }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "People" })).toHaveCount(0);
});

test("finding a patient never puts a name in the address", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.getByLabel("Find a patient").fill("DEMO-32");
  await expect(page.getByRole("row")).toHaveCount(2);
  await expect(page.getByRole("row").nth(1)).toContainText("Mary Sample");
  expect(page.url()).toMatch(/\/work$/);
  await page.getByRole("button", { name: "Clear search" }).click();
  await expect(page.getByLabel("Find a patient")).toHaveValue("");
  await expect(page.getByRole("heading", { name: "Work list" })).toBeVisible();
});

test("a manager gives a request to someone else", async ({ page }) => {
  await signIn(page, "Marcus Demo");
  await page.getByRole("link", { name: "Work list" }).click();
  await page.getByRole("button", { name: /^All/ }).click();
  const owner = page.getByLabel("Owner of Mary Sample");
  await owner.selectOption({ label: "Dana Demo" });
  await expect(page.getByText("Mary Sample is now assigned to Dana Demo.")).toBeVisible();
  await expect(owner.locator("option:checked")).toHaveText("Dana Demo");
  await expectAccessible(page);
  await owner.selectOption({ label: "Priya Demo" });
  await expect(page.getByText("Mary Sample is now assigned to Priya Demo.")).toBeVisible();
});

for (const width of [390, 768, 1280]) {
  test(`fits a ${width} pixel screen`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await signIn(page, "Marcus Demo");
    for (const [name, table] of [
      ["Overview", "Next to send"],
      ["Work list", "Requests"],
    ] as const) {
      await page.getByRole("link", { name }).click();
      await expect(page.getByRole("region", { name: table })).toBeVisible();
      const wide = await page.evaluate(() => {
        const main = document.querySelector("main");
        return main ? main.scrollWidth - main.clientWidth : -1;
      });
      expect(wide).toBe(0);
    }
  });
}

test("opening a patient cancels a search that has not started yet", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.getByLabel("Find a patient").fill("Rob");
  await page.getByRole("link", { name: "John Doe" }).click();
  await page.waitForTimeout(600);
  await expect(page.getByRole("heading", { name: "John Doe", level: 1 })).toBeVisible();
});
