import { expect, expectAccessible, linkFromEmail, PASSWORD, signIn, test } from "./app";

test("sign in, lock, come back to the same page", async ({ page }) => {
  await signIn(page, "Marcus Demo");
  await page.getByRole("link", { name: "Activity log" }).click();
  await expect(page.getByRole("heading", { name: "Activity log" })).toBeVisible();
  await page.getByRole("button", { name: "Lock", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Screen locked" })).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  await expectAccessible(page);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Unlock" }).click();
  await expect(page.getByRole("heading", { name: "Activity log" })).toBeVisible();
  await page.getByRole("button", { name: "Lock", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Screen locked" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("locks after 15 quiet minutes", async ({ page }) => {
  await page.clock.install();
  await signIn(page, "Priya Demo");
  await expect(page.getByRole("table")).toBeVisible();
  await page.clock.runFor("14:00");
  await expect(page.getByRole("table")).toBeVisible();
  await page.clock.runFor("01:10");
  await expect(page.getByRole("heading", { name: "Screen locked" })).toBeVisible();
  await expect(page.getByText("Karen")).toHaveCount(0);
});

test("a wrong password says so and keeps people out", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill("nobody@demo.example");
  await page.getByLabel("Password", { exact: true }).fill("wrong");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("incorrect");
  await expectAccessible(page);
});

test("reset a forgotten password by email", async ({ page }) => {
  // Setting the same password again keeps the demo usable for the other tests.
  const email = "elena.demo@demo.example";
  await page.goto("/");
  await page.getByRole("link", { name: "Forgot your password?" }).click();
  await page.getByLabel("Your work email").fill(email);
  await page.getByRole("button", { name: "Send a link" }).click();
  await expect(page.getByRole("status").first()).toContainText("on its way");
  const link = await linkFromEmail(page, email);
  await page.goto(link);
  await expect(page).toHaveURL(/\/set-password$/);
  await page.getByLabel("New password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm new password").fill("something else entirely");
  await page.getByRole("button", { name: "Save password" }).click();
  await expect(page.getByRole("alert")).toContainText("don't match");
  await expectAccessible(page);
  await page.getByLabel("Confirm new password").fill(PASSWORD);
  await page.getByRole("button", { name: "Save password" }).click();
  await page.getByRole("link", { name: "Go to sign in" }).click();
  await signIn(page, "Elena Demo");
});

test("a lock holds when the server cannot be reached", async ({ page, context }) => {
  await signIn(page, "Priya Demo");
  const other = await context.newPage();
  await other.goto("/work");
  await expect(other.getByRole("table")).toBeVisible();
  await page.route("**/api/session**", (route) => route.fulfill({ status: 500, body: "{}" }));
  await page.getByRole("button", { name: "Lock", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Screen locked" })).toBeVisible();
  await expect(other.getByRole("heading", { name: "Screen locked" })).toBeVisible();
  await page.getByRole("button", { name: "Sign in as someone else" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  await page.unrouteAll();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});
