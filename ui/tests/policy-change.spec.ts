import { expect, expectAccessible, signIn, signOut, test } from "./app";

const NAME = "Facet joint denervation";

test("a policy change goes from suggestion to approval", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  const row = page.getByRole("row", { name: new RegExp(NAME) });
  await expect(row).toContainText("Policy changed");
  await page.getByRole("link", { name: NAME }).click();
  const panel = page.getByRole("region", { name: "Policy change", exact: true });
  await expect(panel.getByRole("group", { name: "Policy before" })).toContainText("six months");
  await expect(panel.locator("[aria-current=step]")).toHaveText("Wording checked");
  await expect(panel).toContainText("Suggested by the AI");
  await expectAccessible(page);

  await panel.getByLabel("New wording").fill("At least 50% better pain for 6 months, or movement");
  await panel.getByRole("button", { name: "Add to draft" }).click();
  await expect(panel).toContainText("Accepted with other wording by Priya Demo");
  await expect(panel).toContainText("at least 50% better pain for at least 6 months");
  await expect(panel).toContainText("Changed by Priya Demo");
  await page.getByRole("button", { name: "Send for approval" }).click();
  await expect(panel.locator("[aria-current=step]")).toHaveText("A second person approves");
  await expect(panel.getByRole("button", { name: "Write your own wording" })).toHaveCount(0);

  await signOut(page);
  await signIn(page, "Marcus Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  await page.getByRole("link", { name: NAME }).click();
  await page.getByRole("button", { name: "Approve version 2" }).click();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(panel).toContainText("was checked against this policy");
  await expectAccessible(page);
});

test("a manager lists the order codes to look for", async ({ page }) => {
  await signIn(page, "Elena Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  const row = page.getByRole("row", { name: /^Botox for chronic migraine/ });
  await expect(row).toContainText("No order codes");
  await row.getByRole("link", { name: "Botox for chronic migraine" }).click();
  const codes = page.getByRole("region", { name: "Order codes" });
  await codes.getByLabel("Code", { exact: true }).fill("J0585");
  await codes.getByRole("button", { name: "Add code" }).click();
  await expect(codes.getByRole("listitem")).toHaveText(/HCPCS J0585/);
  await expectAccessible(page);
  await page.getByRole("main").getByRole("link", { name: "Checklists" }).click();
  await expect(row).not.toContainText("No order codes");
  await row.getByRole("link", { name: "Botox for chronic migraine" }).click();
  await codes.getByRole("button", { name: "Remove HCPCS J0585" }).click();
  await expect(codes).toContainText("No codes yet");
});

test("a specialist reads the order codes and cannot change them", async ({ page }) => {
  await signIn(page, "Priya Demo");
  await page.getByRole("link", { name: "Checklists" }).click();
  await page.getByRole("link", { name: "Botox for chronic migraine" }).click();
  await expect(page.getByRole("region", { name: "Order codes" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add code" })).toHaveCount(0);
});
