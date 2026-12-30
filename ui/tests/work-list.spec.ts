import { expect, expectAccessible, signIn, signOut, test } from "./app";

test("a specialist sees their own work, most urgent first", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await expect(page.getByLabel("Mine and unassigned")).toBeChecked();
  await expectAccessible(page);
  await page.getByLabel("Mine and unassigned").uncheck();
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
  const owner = page.getByLabel("Assigned to, for James Demo");
  await owner.selectOption({ label: "Priya Demo" });
  await expect(page.getByText("James Demo is now assigned to Priya Demo.")).toBeVisible();
  await expect(owner.locator("option:checked")).toHaveText("Priya Demo");
  await expectAccessible(page);
  await owner.selectOption({ label: "Dana Demo" });
  await expect(page.getByText("James Demo is now assigned to Dana Demo.")).toBeVisible();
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

test("a manager sees every column on a small laptop", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 760 });
  await signIn(page, "Marcus Demo");
  for (const [link, name] of [
    ["Overview", "Next to send"],
    ["Work list", "Requests"],
  ] as const) {
    await page.getByRole("link", { name: link, exact: true }).click();
    const table = page.getByRole("region", { name });
    await expect(table).toBeVisible();
    expect(await table.evaluate((box) => box.scrollWidth - box.clientWidth), name).toBe(0);
  }
});

test("only the parts inside the page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 760 });
  await signIn(page, "Marcus Demo");
  const spill = () =>
    page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  for (const link of ["Overview", "Work list", "Activity log", "Checklists"]) {
    await page.getByRole("link", { name: link, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await spill(), link).toBeLessThanOrEqual(0);
  }
  await page.getByRole("link", { name: "Work list" }).click();
  await page.getByRole("button", { name: /^All/ }).click();
  await page.getByRole("link", { name: "Karen Testcase" }).click();
  for (const tab of ["Checklist", "Package", "Decision", "History"]) {
    await page.getByRole("button", { name: tab, exact: true }).click();
    expect(await spill(), tab).toBeLessThanOrEqual(0);
  }
});

test("the demo notice moves and can be paused", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const track = page.locator(".demo-strip .track");
  const state = () => track.evaluate((element) => getComputedStyle(element).animationPlayState);
  expect(await state()).toBe("running");
  await page.getByRole("button", { name: "Pause the notice" }).click();
  await page.mouse.move(0, 400);
  expect(await state()).toBe("paused");
});

test("opening a patient cancels a search that has not started yet", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.getByLabel("Find a patient").fill("Rob");
  await page.getByRole("link", { name: "John Doe" }).click();
  await page.waitForTimeout(600);
  await expect(page.getByRole("heading", { name: "John Doe", level: 1 })).toBeVisible();
});

test("signing out leaves the patient's address", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.getByRole("table").getByRole("link").first().click();
  await expect(page).toHaveURL(/\/requests\//);
  await signOut(page);
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByLabel("Demo notice")).toHaveCount(0);
});
