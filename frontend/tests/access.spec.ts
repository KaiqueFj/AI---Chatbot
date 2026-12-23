import { expect, test } from "@playwright/test";
import { auth, demoSession, fixtureToken, listen, proxy } from "./helpers";

test("local API enforces backend authorization and the frontend origin and route boundary", async ({ request }, { project }) => {
  test.skip(project.name !== "desktop", "HTTP behavior is independent of viewport");
  const noCredentials = await request.get(proxy + "/appointments");
  expect(noCredentials.status()).toBe(401);
  expect(noCredentials.headers()["cache-control"]).toBe("no-store");
  expect((await request.get(proxy + "/appointments", { headers: auth })).status()).toBe(200);
  for (const path of ["metrics", "webhook", "openapi.json"]) {
    expect((await request.get(proxy + "/" + path, { headers: auth })).status()).toBe(404);
  }
  const mutation = { headers: { ...auth, Origin: "http://localhost:3100" }, data: { ticket_id: 1 } };
  expect((await request.post(proxy + "/handoffs/takeover", mutation)).status()).toBe(403);
  expect((await request.post(proxy + "/handoffs/takeover", { ...mutation, headers: auth })).status()).toBe(403);
  const wrongSite = await request.get(proxy + "/appointments", { headers: { ...auth, "Sec-Fetch-Site": "cross-site" } });
  expect(wrongSite.status()).toBe(403);
  const bypass = await request.get(listen.backend + "/api/appointments", { headers: { ...auth, Origin: listen.dashboard } });
  expect(bypass.status()).toBe(403);
  const allowed = await request.get(proxy + "/appointments", { headers: auth });
  expect(allowed.headers()["set-cookie"]).toBeUndefined();
  expect(await allowed.json()).toMatchObject({ appointments: expect.arrayContaining([expect.objectContaining({ professional: "Camila" })]) });
});

test("credentials stay in memory and chat remains available separately", async ({ page }) => {
  await page.addInitScript((id) => localStorage.setItem("barber-ai-session", id), demoSession);
  await page.goto("/");
  const input = page.getByLabel("Token de acesso");
  await input.fill("invalid_fictional_dashboard_token");
  await page.getByRole("button", { name: "Desbloquear painel" }).click();
  await expect(page.getByText("Token de acesso inválido.")).toBeVisible();
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await page.getByRole("button", { name: "Abrir chat de teste" }).click();
  await page.getByRole("button", { name: "Meus horários" }).click();
  await expect(page.getByRole("dialog")).toContainText("Corte feminino");
  await page.getByRole("button", { name: "Fechar" }).click();
  await page.getByRole("button", { name: "Voltar ao acesso administrativo" }).click();
  await input.fill(fixtureToken);
  await page.getByRole("button", { name: "Desbloquear painel" }).click();
  await expect(page.getByRole("heading", { name: "Agenda", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Bloquear painel" })).toBeFocused();
  await page.getByRole("button", { name: "Bloquear painel" }).click();
  await expect(input).toBeFocused();
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await expect(page.getByText("Corte feminino", { exact: true })).toHaveCount(0);
  expect(JSON.stringify(await page.evaluate(() => [localStorage, sessionStorage]))).not.toContain(fixtureToken);
  await page.reload();
  await expect(input).toBeVisible();
});

test("tenant paths isolate credentials, demo sessions and conversation history", async ({ page, request }) => {
  const base = (shop: string) => listen.dashboard + "/t/" + shop + "/api/dashboard";
  const headers = { Origin: listen.dashboard, Authorization: auth.Authorization + "_alpha" };
  expect((await request.get(base("alpha") + "/admin/access", { headers })).status()).toBe(204);
  expect((await request.get(base("beta") + "/admin/access", { headers })).status()).toBe(401);
  expect((await request.get(base("Invalid") + "/business")).status()).toBe(404);
  expect((await request.get(base("unknown") + "/business")).status()).toBe(404);
  const sessions = [];
  for (const shop of ["alpha", "beta"]) {
    await page.goto("/t/" + shop);
    await page.getByRole("button", { name: "Abrir chat de teste" }).click();
    const sent = page.waitForResponse(r => r.url() === base(shop) + "/chat");
    await page.getByRole("button", { name: "Agendar", exact: true }).click();
    const response = await sent;
    expect(response.ok()).toBeTruthy();
    const id = response.request().postDataJSON().session_id;
    expect(id).toBeTruthy();
    expect(await page.evaluate(s => localStorage.getItem("barber-ai-session:/t/" + s + "/"), shop)).toBe(id);
    sessions.push(id);
  }
  expect(sessions[0]).not.toBe(sessions[1]);
  for (const shop of ["alpha", "beta"]) {
    const history = await request.post(base(shop) + "/customer/conversation", {
      headers: { Origin: listen.dashboard }, data: { session_id: sessions[0] },
    });
    expect(history.ok()).toBeTruthy();
    expect((await history.json()).turns.length > 0).toBe(shop === "alpha");
  }
});
