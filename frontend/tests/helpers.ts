import { expect, type Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";

export const fixtureToken = "dashboard_acceptance_fictional_token_2026";
export const demoSession = "6dcaf51a-dc06-409e-b515-b087d3292df7";
export const listen = { backend: "http://127.0.0.1:8765", dashboard: "http://127.0.0.1:3100" };

export const auth = { Authorization: "Bearer " + fixtureToken };
export const proxy = listen.dashboard + "/api/dashboard";

export async function unlock(page: Page) {
  await page.goto(listen.dashboard);
  await page.getByLabel("Token de acesso").fill(fixtureToken);
  await page.getByRole("button", { name: "Desbloquear painel" }).click();
  await expect(page.getByRole("heading", { name: "Agenda", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Corte feminino/ }).last()).toBeVisible();
}

export async function navigate(page: Page, name: string) {
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  if (await menu.isVisible() && await menu.getAttribute("aria-expanded") === "false") await menu.click();
  await page.getByRole("navigation").getByRole("button", { name, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name, exact: true })).toBeVisible();
}

export async function capture(page: Page, name: string) {
  const directory = resolve(process.env.ATENDEFLOW_SCREENSHOT_DIR ?? "test-results/screenshots");
  await mkdir(directory, { recursive: true });
  await page.mouse.move(0, 0);
  await page.screenshot({ path: resolve(directory, name + ".png"), animations: "disabled", fullPage: true });
}
