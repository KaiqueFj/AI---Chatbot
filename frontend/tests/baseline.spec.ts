import { expect, test } from "@playwright/test";
import { capture, navigate, unlock } from "./helpers";

test("dashboard reference views", async ({ page }, { project }) => {
  await unlock(page);
  await capture(page, "reference-" + project.name + "-agenda-light");
  const theme = page.getByRole("button", { name: "Tema escuro" });
  await theme.click();
  await expect(theme).toHaveAttribute("aria-pressed", "true");
  await capture(page, "reference-" + project.name + "-agenda-dark");
  await theme.click();
  await navigate(page, "Visão geral");
  await expect(page.getByRole("region", { name: "Visão geral", exact: true })
    .getByText("R$ 130,00", { exact: true })).toBeVisible();
  await capture(page, "reference-" + project.name + "-overview");
});
