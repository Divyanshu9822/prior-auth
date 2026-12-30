import type { Page } from "@playwright/test";

import { expect, expectAccessible, signIn, test } from "./app";

async function open(page: Page, person: string, patient: string) {
  await signIn(page, person);
  await page.getByLabel("Find a patient").fill(patient);
  await expect(page.getByRole("heading", { name: "Search results" })).toBeVisible();
  await page.getByRole("link", { name: patient }).click();
}

test("a ready request is built, sent and answered", async ({ page }) => {
  await open(page, "Priya Demo", "George Fictional");
  await page.getByRole("button", { name: "Build and send" }).click();
  await page.getByRole("button", { name: "Build the package" }).click();
  const first = page.getByRole("img", { name: /^Package page 1 of/ });
  await expect
    .poll(() => first.evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(800);
  await expectAccessible(page);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download the PDF" }).click();
  expect((await download).suggestedFilename()).toBe("prior-authorization.pdf");
  await page.getByLabel("How was it sent?").selectOption("fax");
  await page.getByRole("button", { name: "Mark as sent" }).click();
  await expect(page.getByRole("heading", { name: /^Waiting for/ })).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Tracking number (UTN)").fill("DEMO-0600");
  await page.getByRole("button", { name: "Save decision" }).click();
  await expect(page.getByText("The treatment is inside the approved time.")).toBeVisible();
});

test("a refusal becomes a resubmission", async ({ page }) => {
  await open(page, "Priya Demo", "Patricia Specimen");
  await page.getByRole("button", { name: "See the reason" }).click();
  await page.getByLabel("Medicines tried").check();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Start a resubmission" }).click();
  await expect(page.getByText(/^Look at this again.*does not give the dose/)).toBeVisible();
  await page.getByRole("button", { name: "Decision" }).click();
  await page.getByRole("link", { name: "Open the earlier submission" }).click();
  await expect(page.getByText("A resubmission replaced this request.")).toBeVisible();
});

test("a manager sees the package and cannot send it", async ({ page }) => {
  await open(page, "Marcus Demo", "Barbara Placeholder");
  await page.getByRole("button", { name: "Package" }).click();
  await expect(page.getByRole("img", { name: /^Package page 1 of/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download the PDF" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mark as sent" })).toHaveCount(0);
});
