import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page } from "@playwright/test";

export const PASSWORD = "try-the-demo-clinic";
export const MAIL = `http://localhost:${process.env.MAIL_PORT ?? 8125}`;

/** Every test fails if the browser reports an error, including a blocked script or style. */
export const test = base.extend({
  page: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => {
      const expected = /status of [45]\d\d/.test(message.text());
      if (message.type() === "error" && !expected) problems.push(message.text());
    });
    await use(page);
    expect(problems).toEqual([]);
  },
});

export { expect };

export async function signIn(page: Page, name: string, password = PASSWORD) {
  await page.goto("/");
  await page.getByRole("button", { name: new RegExp(name) }).click();
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Lock", exact: true })).toBeVisible();
}

export async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account/ }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
}

export async function expectAccessible(page: Page) {
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}

export async function linkFromEmail(page: Page, to: string): Promise<string> {
  let text = "";
  await expect(async () => {
    const query = encodeURIComponent(`to:${to}`);
    const found = await page.request.get(`${MAIL}/api/v1/search?query=${query}`);
    const id = (await found.json()).messages[0].ID;
    text = (await (await page.request.get(`${MAIL}/api/v1/message/${id}`)).json()).Text;
  }).toPass({ timeout: 10_000 });
  const link = /http\S+set-password#\S+/.exec(text)?.[0];
  if (!link) throw new Error("The email has no link");
  return link;
}
