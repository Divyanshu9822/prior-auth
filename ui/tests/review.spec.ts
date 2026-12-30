import type { Page } from "@playwright/test";

import { expect, expectAccessible, signIn, test } from "./app";

async function open(page: Page, person: string, patient: string) {
  await signIn(page, person);
  await page.getByLabel("Find a patient").fill(patient);
  await expect(page.getByRole("heading", { name: "Search results" })).toBeVisible();
  await page.getByRole("link", { name: patient }).click();
  await expect(page.getByRole("heading", { name: patient, level: 1 })).toBeVisible();
}

test("a specialist confirms a finding and sees the words on the page", async ({ page }) => {
  await open(page, "Priya Demo", "John Doe");
  await expect(page.locator("mark")).toContainText("throbbing");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByText("1 of 15 confirmed")).toBeVisible();
  await expect(page.getByRole("heading", { name: "How long the headaches" })).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("0 of 15 confirmed")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Signs of chronic migraine" })).toBeVisible();
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByText("1 of 15 confirmed")).toBeVisible();
  await page.getByRole("button", { name: /^Signs of chronic migraine/ }).click();
  await page.getByRole("button", { name: "Reopen" }).click();
  await expect(page.getByText("0 of 15 confirmed")).toBeVisible();
});

test("two pages that disagree need a person to choose", async ({ page }) => {
  await open(page, "Priya Demo", "Robert Test");
  await page.getByRole("button", { name: /^Headache days a month/ }).click();
  await expect(page.getByText("The pages do not agree")).toBeVisible();
  await page.getByRole("button", { name: /^18 days a month/ }).click();
  await page.getByRole("button", { name: "Use “18 days a month”" }).click();
  await expect(page.getByText("1 of 15 confirmed")).toBeVisible();
});

test("a missing fact becomes a question, then a page answers it", async ({ page }) => {
  await open(page, "Priya Demo", "Mary Sample");
  await page.getByRole("button", { name: /^Migraine days a month/ }).click();
  await page.getByRole("button", { name: "Ask the doctor" }).click();
  await expect(page.getByLabel("Question", { exact: true })).toHaveValue(/Migraine days a month/);
  await expectAccessible(page);
  await page.getByRole("button", { name: "Copy question" }).click();
  await expect(page.locator(".toast")).toContainText("Question");
  await page.getByRole("button", { name: /^Migraine days a month/ }).click();
  await expect(page.getByText(/^Asked on/)).toBeVisible();
  await page.getByRole("button", { name: "Add proof from a page" }).click();
  await page.getByLabel("Words on the page").fill("not on the page");
  await page.getByLabel("What it says, in short").fill("20");
  await page.getByRole("button", { name: "Add proof", exact: true }).click();
  await expect(page.getByText("These words are not on the page.")).toBeVisible();
  await page.getByLabel("Words on the page").fill("20 headache days a month");
  await page.getByRole("button", { name: "Add proof", exact: true }).click();
  await expect(page.getByText("1 of 15 confirmed")).toBeVisible();
});

test("words selected on the page become proof", async ({ page }) => {
  await open(page, "Priya Demo", "Linda Example");
  await page.getByRole("button", { name: /^Medicines tried/ }).click();
  await page.locator(".sheet .text").selectText();
  await page.locator(".sheet .text").dispatchEvent("mouseup");
  await page.getByRole("button", { name: "Use selected words" }).click();
  await expect(page.getByLabel("Words on the page")).toHaveValue(/Duloxetine/);
});

test("a page of someone else stays covered until opened", async ({ page }) => {
  await open(page, "Priya Demo", "Linda Example");
  await page.getByLabel("Page to show").selectOption({ index: 1 });
  await expect(page.getByText("This page may belong to someone else")).toBeVisible();
  await expect(page.getByText("Nortriptyline")).toHaveCount(0);
  await page.getByRole("button", { name: "Open to check" }).click();
  await expect(page.getByText("Nortriptyline")).toBeVisible();
  await expectAccessible(page);
});

test("a manager reads a request and its history, and changes nothing", async ({ page }) => {
  await open(page, "Marcus Demo", "William Mock");
  await expect(page.getByText("This request was sent, so the checklist is locked.")).toBeVisible();
  await page.getByRole("button", { name: "History" }).click();
  await expect(page.getByText("Marked as sent by fax")).toBeVisible();
  await expect(page.getByText("Opened the request").first()).toBeVisible();
  await expectAccessible(page);
});

test("the request fits a small screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await open(page, "Priya Demo", "John Doe");
  const wide = await page.evaluate(() => {
    const main = document.querySelector("main");
    return main ? main.scrollWidth - main.clientWidth : -1;
  });
  expect(wide).toBe(0);
});

test("an added file is checked before it can be used", async ({ page }) => {
  await open(page, "Dana Demo", "Thea Sandbox");
  await page.getByRole("button", { name: "Add a file" }).click();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Add file" }).click();
  await expect(page.getByText("Placeholder Family Clinic")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "Picture" }).click();
  const picture = page.getByRole("img", { name: /Faxed clinic note/ });
  await expect
    .poll(() => picture.evaluate((i: HTMLImageElement) => i.naturalWidth))
    .toBeGreaterThan(500);
  await page.getByRole("button", { name: "Add a file" }).click();
  await page.getByLabel("Sample file").selectOption("other_patient");
  await page.getByRole("button", { name: "Add file" }).click();
  await expect(page.getByText("This page may belong to someone else")).toBeVisible({
    timeout: 15_000,
  });
});

test("a request can be started by hand", async ({ page }) => {
  await signIn(page, "Dana Demo");
  await page.getByRole("button", { name: "New request" }).click();
  await page.getByLabel("Patient's full name").fill("Nora Invented");
  await page.getByLabel("Birth date").fill("1950-04-01");
  await page.getByLabel("Record number (MRN)").fill("NEW-1");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Start request" }).click();
  await expect(page.getByRole("heading", { name: "Nora Invented" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /record|files?|proof/i })).toBeVisible();
  await expect(page.getByText("0 of 15 confirmed")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("mark")).toContainText("throbbing");
  await page.getByRole("button", { name: /^Migraine days a month/ }).click();
  await expect(page.getByText(/^Closest match in the record/)).toBeVisible();
  await expectAccessible(page);
});

test("a new note answers the question for the doctor", async ({ page }) => {
  await open(page, "Priya Demo", "Susan Trial");
  await page.getByRole("button", { name: /^Effect on daily life/ }).click();
  await page.getByRole("button", { name: "Check for new notes" }).click();
  await expect(page.getByText(/You can leave this page\.$/)).toBeVisible();
  await expect(page.locator("mark")).toContainText("HIT-6 score measured today is 64", {
    timeout: 30_000,
  });
  await expectAccessible(page);
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.locator(".toast")).toContainText("Every item is confirmed.");
  await page.getByRole("button", { name: "Package", exact: true }).click();
  await page.getByRole("button", { name: "Build the package" }).click();
  const list = page.getByRole("navigation", { name: "Pages in the package" });
  await expect(list.getByRole("button", { name: /Addendum/ })).toBeVisible({ timeout: 15_000 });
  await expectAccessible(page);
});

test("counts from before and after treatment are shown as bars", async ({ page }) => {
  await open(page, "Dana Demo", "Thea Sandbox");
  await page.getByRole("button", { name: /^Migraine days, before and after/ }).click();
  await expect(page.getByText("Down 57%")).toBeVisible();
  await expectAccessible(page);
});
