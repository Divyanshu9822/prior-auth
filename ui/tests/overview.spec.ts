import { expect, expectAccessible, signIn, test } from "./app";

test("a manager starts on the overview and opens the work behind a number", async ({ page }) => {
  await signIn(page, "Marcus Demo");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Next to send" })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: /waiting for a doctor or payer/ }).click();
  await expect(page.getByRole("button", { name: /^Waiting/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});
