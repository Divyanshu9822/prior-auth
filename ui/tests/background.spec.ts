import type { Page } from "@playwright/test";

import { expect, expectAccessible, signIn, test } from "./app";

async function start(page: Page, name: string) {
  await page.getByRole("button", { name: "New request" }).click();
  await page.getByLabel("Patient's full name").fill(name);
  await page.getByLabel("Birth date").fill("1961-05-04");
  await page.getByLabel("Record number (MRN)").fill(`BG-${Date.now()}`);
  await page.getByRole("button", { name: "Start request" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
}

test("a person who leaves the page is told when the work is done", async ({ page }) => {
  await signIn(page, "Priya");
  await page.goto("/work");
  // Holds the first answers back, so the person has left before the quick demo is done.
  let id = "";
  await page.route("**/api/background", async (route) => {
    if (!id) return route.fallback();
    const running = {
      request_id: id,
      step: "search",
      state: "running",
      ahead: 0,
      done: 0,
      total: 0,
    };
    return route.fulfill({ json: { running: [running], ended: [], usual_seconds: 130 } });
  });
  await start(page, "Rita Elsewhere");
  id = page.url().split("/").pop() ?? "";
  await page.getByRole("link", { name: "Work list", exact: true }).click();
  await expect(page.getByRole("button", { name: "Working on 1" })).toBeVisible();
  const row = page.getByRole("row", { name: /Rita Elsewhere/ });
  await expect(row).toContainText("Searching for proof, usually about 2 minutes");

  await page.getByRole("button", { name: "Working on 1" }).click();
  const list = page.getByRole("region", { name: "Background work" });
  await expect(list.getByRole("link", { name: "Rita Elsewhere" })).toBeVisible();
  await expectAccessible(page);

  await page.unroute("**/api/background");
  await expect(page.getByText("A request is ready for you to look at.")).toBeVisible();
  await expect(row).toContainText("In review");
  await expect(row).not.toContainText("Searching for proof");
  await list.getByRole("link", { name: "Rita Elsewhere" }).click();
  await expect(page.getByRole("heading", { name: "Rita Elsewhere" })).toBeVisible();
  await expect(list).toBeHidden();
});

test("the list says what waits, what is tried again and what failed", async ({ page }) => {
  const step = (id: string, step: string, state: string, more = {}) => ({
    request_id: `00000000-0000-7000-8000-00000000000${id}`,
    step,
    state,
    ahead: 0,
    done: 0,
    total: 0,
    ...more,
  });
  const failed = { ...step("4", "", ""), failed: true, ended_at: "2030-01-01T00:00:00Z" };
  let running = [
    step("1", "search", "waiting", { ahead: 2 }),
    step("2", "check", "running", { done: 12, total: 47 }),
    step("3", "read", "again"),
  ];
  await page.route("**/api/background", (route) =>
    route.fulfill({ json: { running, ended: [failed], usual_seconds: null } }),
  );
  await signIn(page, "Priya");
  await page.getByRole("button", { name: "Working on 3" }).click();
  const list = page.getByRole("region", { name: "Background work" });
  for (const text of [
    "Waiting to search for proof, 2 ahead",
    "Checking files, 12 of 47 done",
    "Could not read the record, trying again",
    "Could not finish. Search again, or add the proof yourself.",
  ])
    await expect(list.getByText(text)).toBeVisible();
  running = [];
  await expect(page.getByRole("button", { name: "1 needs you" })).toBeVisible();
});

test("an administrator does not see patients' background work", async ({ page }) => {
  await signIn(page, "Alex");
  await expect(page.getByRole("button", { name: "Nothing running" })).toHaveCount(0);
});

test("a record that could not be checked can be searched again", async ({ page }) => {
  await signIn(page, "Dana");
  await page.goto("/work");
  let asked: string[] = [];
  // Every item of this request, as they are after the EHR could not be reached.
  await page.route(/\/api\/requests\/[0-9a-f-]+$/, async (route) => {
    const answer = await route.fetch();
    const data = await answer.json();
    if (!asked.length) for (const item of data.items) item.status = "could_not_check";
    await route.fulfill({ response: answer, json: data });
  });
  await page.route("**/look-again", (route) => {
    asked = route.request().postDataJSON().items;
    return route.continue();
  });
  await page.getByRole("link", { name: "James Demo" }).click();
  await page.getByRole("button", { name: "Search again" }).click();
  await expect(page.getByText(/You can leave this page\.$/)).toBeVisible();
  expect(asked).toHaveLength(15);
  await expect(page.getByText(/You can leave this page\.$/)).toBeHidden({ timeout: 15_000 });
});

test("news from the background waits for the message before it", async ({ page }) => {
  await signIn(page, "Marcus");
  const request_id = "00000000-0000-7000-8000-000000000001";
  const one = { request_id, step: "search", state: "running", ahead: 0, done: 0, total: 0 };
  let running = true;
  await page.route("**/api/background", (route) =>
    route.fulfill({
      json: running
        ? { running: [one], ended: [], usual_seconds: null }
        : { running: [], ended: [{ request_id, failed: false }], usual_seconds: null },
    }),
  );
  await page.goto("/work");
  await expect(page.getByRole("button", { name: "Working on 1" })).toBeVisible();
  await page.route("**/assignee", (route) => route.fulfill({ status: 204 }));
  await page.getByRole("button", { name: /^All/ }).click();
  const owner = page.getByLabel(/^Owner of/).first();
  const chosen = await owner.inputValue();
  const others = owner.locator(`option:not([value="${chosen}"]):not([value=""])`);
  await owner.selectOption((await others.first().getAttribute("value")) ?? "");
  const toast = page.locator(".toast");
  await expect(toast).toContainText("is now assigned to");
  running = false;
  await expect(page.getByRole("button", { name: "Working on 1" })).toHaveCount(0);
  await expect(toast).toContainText("is now assigned to");
  await expect(toast).toContainText("ready for you to look at", { timeout: 8_000 });
});
