import { expect, test } from "@playwright/test";
import { capture, listen, navigate, unlock } from "./helpers";

test("approved FastAPI dashboard reference", async ({ page }, { project }) => {
  await unlock(page, listen.backend);
  await capture(page, "legacy-" + project.name + "-agenda-light");
  const theme = page.getByRole("button", { name: "Tema escuro" });
  await theme.click();
  await expect(theme).toHaveAttribute("aria-pressed", "true");
  await capture(page, "legacy-" + project.name + "-agenda-dark");
  await theme.click();
  await navigate(page, "Visão geral");
  await expect(page.getByRole("region", { name: "Visão geral", exact: true })
    .getByText("R$ 130,00", { exact: true })).toBeVisible();
  await capture(page, "legacy-" + project.name + "-overview");
});
