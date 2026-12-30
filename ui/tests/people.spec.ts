import { expect, expectAccessible, linkFromEmail, PASSWORD, signIn, signOut, test } from "./app";

test("role changes need the administrator's password", async ({ page }) => {
  await signIn(page, "Alex Demo");
  await expectAccessible(page);
  const box = page.getByLabel("Dana Demo: Authorization Manager");
  await expect(page.getByLabel("Alex Demo: System Administrator")).toBeDisabled();
  await box.check();
  await page.getByRole("button", { name: "Review and save" }).click();
  await expectAccessible(page);
  await page.getByLabel("Your password").fill("wrong");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Roles saved.")).toBeVisible();
  await page.reload();
  await expect(box).toBeChecked();
  await box.uncheck();
  await page.getByRole("button", { name: "Review and save" }).click();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Roles saved.")).toBeVisible();
});

test("a new person gets an invite and chooses their own password", async ({ page }) => {
  const email = `noor.${Date.now()}@demo.example`;
  await signIn(page, "Alex Demo");
  await page.getByRole("button", { name: "Add a person" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Noor Example");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Add and send invite" }).click();
  await expect(page.getByText("Noor Example was added and invited.")).toBeVisible();
  const link = await linkFromEmail(page, email);
  await signOut(page);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto(link);
  await page.getByLabel("New password", { exact: true }).fill("quiet orchard seven bells");
  await page.getByLabel("Confirm new password").fill("quiet orchard seven bells");
  await page.getByRole("button", { name: "Save password" }).click();
  await page.getByRole("link", { name: "Go to sign in" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("quiet orchard seven bells");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Work list" })).toBeVisible();
});

test("an administrator sees account activity and no patients", async ({ page }) => {
  await signIn(page, "Alex Demo");
  await page.getByRole("link", { name: "Account activity" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Patient" })).toHaveCount(0);
  await page.goto("/work");
  await expect(page.getByRole("heading", { name: "People" })).toBeVisible();
});

test("a manager reads and exports the log", async ({ page }) => {
  await signIn(page, "Marcus Demo");
  await page.getByRole("link", { name: "Activity log" }).click();
  await expect(page.getByRole("columnheader", { name: "Patient" })).toBeVisible();
  await expectAccessible(page);
  const saved = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export 90 days" }).click();
  expect((await saved).suggestedFilename()).toMatch(/\.csv$/);
});

test("clinic settings are saved with the administrator's password", async ({ page }) => {
  await signIn(page, "Alex Demo");
  await page.getByRole("link", { name: "Clinic settings" }).click();
  await expectAccessible(page);
  await page.getByLabel("Delete it after a number of years").check();
  await page.getByLabel("Years to keep it").fill("8");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("This cannot be undone")).toBeVisible();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("dialog").getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Years to keep it")).toHaveValue("8");
  await page.getByLabel("Keep it", { exact: true }).check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("dialog").getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved.").last()).toBeVisible();
});
