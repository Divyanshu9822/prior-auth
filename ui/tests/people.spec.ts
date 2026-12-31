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

test("an administrator tests the EHR connection", async ({ page }) => {
  await signIn(page, "Alex Demo");
  await page.getByRole("link", { name: "Clinic settings" }).click();
  const section = page.getByRole("region", { name: "EHR connection" });
  await expect(section.getByText("Simulated EHR")).toBeVisible();
  await expect(section.getByText("never connects to a real one")).toBeVisible();
  await section.getByRole("button", { name: "Test connection" }).click();
  await expect(section.getByRole("status")).toHaveText("Connected");
  await expect(section.getByText("The simulated EHR answered.")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: "Account activity" }).click();
  await expect(page.getByText("Tested the simulated EHR").first()).toBeVisible();
});

test("the demo shows the EHR form but never saves it", async ({ page }) => {
  await signIn(page, "Alex Demo");
  await page.getByRole("link", { name: "Clinic settings" }).click();
  await page
    .getByRole("region", { name: "EHR connection" })
    .getByRole("button", { name: "Edit" })
    .click();
  const form = page.getByRole("region", { name: "Edit the EHR connection" });
  await expect(form.getByText("never connects to a real EHR")).toBeVisible();
  await expect(form.getByRole("button", { name: "Test and save" })).toBeDisabled();
  await expectAccessible(page);
  await form.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("region", { name: "EHR connection" })).toBeVisible();
});

test("an administrator sets up an EHR", async ({ page }) => {
  const nothing = {
    kind: null,
    address: "",
    source: null,
    status: "not_set_up",
    testing: null,
    testing_new: false,
    test: null,
    orders: null,
    settings: null,
    refused: null,
    key: null,
    has_server_connection: false,
    hosts: [],
  };
  let now: object = nothing;
  let sent: unknown;
  await page.route("**/api/clinic/ehr", async (route) => {
    if (route.request().method() !== "POST") return route.fulfill({ json: now });
    sent = route.request().postDataJSON();
    now = { ...now, testing: "waiting", testing_new: true };
    return route.fulfill({ status: 202, json: { id: "1" } });
  });
  await page.route("**/api/clinic/ehr/key", (route) => {
    const key = { created_at: "2026-12-31T10:00:00Z", public: { kty: "RSA", kid: "k-1" } };
    now = { ...now, key };
    return route.fulfill({ status: 201, json: key });
  });
  await signIn(page, "Alex Demo");
  await page.getByRole("link", { name: "Clinic settings" }).click();
  await page.getByRole("button", { name: "Set up" }).click();
  const form = page.getByRole("region", { name: "Set up the EHR connection" });
  await expect(form.getByRole("button", { name: "Test and save" })).toBeDisabled();
  await form.getByRole("button", { name: "Create a key" }).click();
  await expect(form.getByLabel("Public key")).toHaveValue(/"kid": "k-1"/);
  await expectAccessible(page);
  await form.getByLabel("EHR address").fill("https://ehr.example/r4");
  await form.getByLabel("Client ID").fill("our-app");
  await form.getByLabel("Sign-in address").fill("https://ehr.example/token");
  await form.getByLabel("Patient IDs (optional)").fill("12, 34");
  await form.getByRole("button", { name: "Test and save" }).click();
  await page.getByLabel("Your password").fill("typed-here");
  await page.getByRole("dialog").getByRole("button", { name: "Test and save" }).click();
  const section = page.getByRole("region", { name: "EHR connection" });
  await expect(section.getByRole("status")).toHaveText("Testing the new settings");
  expect(sent).toEqual({
    kind: "oracle",
    url: "https://ehr.example/r4",
    token_url: "https://ehr.example/token",
    client_id: "our-app",
    group: "",
    patients: ["12", "34"],
    confirm: "typed-here",
  });
});

test("the menu fits on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "Alex Demo");
  const links = page.getByRole("navigation").first().getByRole("link");
  await expect(links).toHaveCount(4);
  const places = await links.evaluateAll((all) =>
    all.map((link) => {
      const { left, right, top, bottom } = link.getBoundingClientRect();
      return { left, right, top, bottom, cut: link.scrollWidth > link.clientWidth };
    }),
  );
  for (const [i, one] of places.entries()) {
    expect(one.cut).toBe(false);
    expect(one.left).toBeGreaterThanOrEqual(0);
    expect(one.right).toBeLessThanOrEqual(390);
    for (const other of places.slice(i + 1))
      expect(one.right <= other.left || one.bottom <= other.top).toBe(true);
  }
});
