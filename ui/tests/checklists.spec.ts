import type { Page } from "@playwright/test";

import { expect, expectAccessible, signIn, test } from "./app";

const signOut = async (page: Page) => {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
};

test("a new treatment goes from draft to use with two people", async ({ page }) => {
  const name = "Facet injections for back pain";
  await signIn(page, "Priya Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Add a treatment" }).click();
  await page.getByLabel("Treatment and diagnosis").fill(name);
  await page.getByLabel("Payer", { exact: true }).fill("Medicare");
  await page.getByLabel("Region or plan").fill("J15");
  await page.getByLabel("Policy number").fill("L38773");
  await page.getByLabel("Policy title").fill("Facet Joint Interventions");
  await page.getByLabel("Link to the policy page").fill("https://www.cms.gov/example");
  await page.getByLabel("Policy version").fill("1");
  await page.getByLabel("Policy in effect from").fill("2026-04-09");
  await page.getByLabel("Days the payer has to answer").fill("7");
  await page.getByLabel("Days an approval lasts").fill("120");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Create draft" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await expect(page.getByRole("button", { name: "Send for approval" })).toBeDisabled();
  await page.getByRole("button", { name: "Add a rule" }).click();
  await page.getByLabel("Topic").fill("How long the pain has lasted");
  await page.getByLabel("Group").fill("Diagnosis");
  await page.getByLabel("What must be shown").fill("Back pain for 3 months");
  await page.getByLabel("Sentence in the policy").fill("Pain of at least 3 months.");
  await page.getByRole("button", { name: "Save rule" }).click();
  await expect(page.getByRole("cell", { name: /Back pain for 3 months/ }).first()).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Change time limits" }).click();
  await page.getByLabel("Days an approval lasts").fill("90");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(/an approval lasts 90 days/)).toBeVisible();
  await page.getByRole("button", { name: "Send for approval" }).click();
  await expect(page.getByText("Waiting for a manager to approve it.")).toBeVisible();
  await signOut(page);
  await signIn(page, "Marcus Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  await page.getByRole("link", { name }).click();
  const calls: string[] = [];
  page.on("request", (call) => {
    if (call.method() === "POST") calls.push(call.url().split("/").at(-1) ?? "");
  });
  await page.getByRole("button", { name: "Approve version 1" }).click();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText(/approved by Marcus Demo/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a rule" })).toHaveCount(0);
  expect(calls).toEqual(["approve"]);
});

test("a policy change makes a new version and keeps the old one", async ({ page }) => {
  await signIn(page, "Marcus Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  await page.getByRole("link", { name: "Botox for chronic migraine" }).click();
  await page.getByRole("button", { name: "Start a new version" }).click();
  await page.getByLabel("The payer published a new policy").check();
  await page.getByLabel("Link to the policy page").fill("https://www.cms.gov/example");
  await page.getByLabel("Policy version").fill("8");
  await page.getByLabel("Policy in effect from").fill("2027-03-01");
  await page.getByRole("button", { name: "Start draft" }).click();
  await page.getByRole("button", { name: "Edit: Headache days a month" }).click();
  await page.getByLabel("What must be shown").fill("At least 14 headache days a month");
  await page.getByRole("button", { name: "Save rule" }).click();
  await expect(page.getByRole("row", { name: /At least 14 headache days/ })).toContainText(
    "Policy version 8",
  );
  await page.getByRole("button", { name: "Send for approval" }).click();
  await expect(page.getByText(/another manager must approve it/)).toBeVisible();
  await page.getByLabel("Version", { exact: true }).selectOption("1");
  await expect(page.getByRole("cell", { name: /At least 15 headache days a month/ })).toBeVisible();
});

test("an administrator reads checklists and cannot change them", async ({ page }) => {
  await signIn(page, "Alex Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  await expect(page.getByRole("link", { name: "Botox for chronic migraine" })).toBeVisible();
  await expect(page.getByText("Your clinic has this one")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a treatment" })).toHaveCount(0);
});
