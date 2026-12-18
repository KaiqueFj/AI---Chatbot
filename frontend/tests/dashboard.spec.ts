import { expect, test } from "@playwright/test";
import { capture, demoSession, fixtureToken, listen, navigate, unlock } from "./helpers";

const auth = { Authorization: "Bearer " + fixtureToken };
const proxy = listen.dashboard + "/api/dashboard";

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
  expect(await allowed.json()).toMatchObject({ appointments: expect.arrayContaining([expect.objectContaining({ professional: "Ana" })]) });
});

test("agenda, themes, and database-backed overview at the reference viewport", async ({ page }, { project }) => {
  const issues: string[] = [];
  page.on("pageerror", (error) => issues.push(error.message));
  await unlock(page);
  const shellWidth = await page.locator("body").evaluate((element) => element.scrollWidth);
  expect(shellWidth).toBeLessThanOrEqual(page.viewportSize()!.width);
  await capture(page, "next-" + project.name + "-agenda-light");
  const theme = page.getByRole("button", { name: "Tema escuro" });
  await theme.click();
  await expect(theme).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await capture(page, "next-" + project.name + "-agenda-dark");
  await theme.click();
  const today = page.getByRole("button").and(page.locator('[aria-current="date"]'));
  await expect(today).toHaveCount(1);
  const title = page.locator(".calendar-heading h2");
  const week = await title.textContent();
  await page.getByRole("button", { name: "Próximo período" }).click();
  await expect(title).not.toHaveText(week!);
  await page.getByRole("button", { name: "Período anterior" }).click();
  await expect(title).toHaveText(week!);
  await page.getByRole("button", { name: "Mês", exact: true }).click();
  await expect(page.locator(".calendar-date")).toHaveCount(await page.locator(".fc-daygrid-day").count());
  await expect(today).toBeVisible();
  await page.getByRole("button", { name: "Dia", exact: true }).click();
  await page.getByRole("button", { name: "Próximo período" }).click();
  await page.getByRole("button", { name: "Hoje", exact: true }).click();
  const daily = page.locator("#day-agenda");
  await expect(daily.getByText("Corte feminino", { exact: true })).toBeVisible();
  await expect(daily.getByText("Cancelado", { exact: true })).toBeVisible();
  await page.getByLabel("Profissional", { exact: true }).selectOption("Ana");
  await expect(daily.getByText("Cancelado", { exact: true })).toHaveCount(0);
  const appointment = daily.getByRole("button", { name: /Corte feminino/ });
  await appointment.focus();
  await page.keyboard.press("Enter");
  const details = page.getByRole("dialog", { name: "Detalhes do agendamento" });
  await expect(details).toContainText("11:00");
  await expect(details).toContainText("Confirmado");
  await page.keyboard.press("Escape");
  await expect(details).toBeHidden();
  await expect(appointment).toBeFocused();
  await page.getByLabel("Profissional", { exact: true }).selectOption("");
  await navigate(page, "Visão geral");
  await expect(page.getByText("R$ 130,00", { exact: true })).toBeVisible();
  await expect(page.locator(".stats strong")).toHaveText(["2", "1", /130,00/]);
  await expect(page.getByRole("heading", { name: "Movimento da semana" })).toBeVisible();
  const totals = page.locator(".chart-totals strong");
  await expect(totals).toHaveCount(7);
  expect((await totals.allTextContents()).map(Number).sort((a, b) => a - b)).toEqual([0, 0, 0, 0, 0, 1, 2]);
  await expect(page.locator(".team-row")).toHaveCount(2);
  await capture(page, "next-" + project.name + "-overview");
  await page.getByRole("button", { name: /Abrir agenda/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Agenda" })).toBeVisible();
  expect(issues).toEqual([]);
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

test("operational handoff, WhatsApp recovery, chat history and profile revision persist", async ({ page, request }, { project }) => {
  test.skip(project.name !== "desktop", "Shared fixture mutations run in one viewport");
  await page.addInitScript((id) => localStorage.setItem("barber-ai-session", id), demoSession);
  await unlock(page);
  await navigate(page, "Conversas");
  await page.getByRole("button", { name: "Assumir atendimento" }).click();
  await expect(page.getByText("Automação pausada")).toBeVisible();
  expect(await (await request.get(proxy + "/handoffs", { headers: auth })).json()).toMatchObject({
    requests: [expect.objectContaining({ automation_paused: true })],
  });
  await page.getByRole("button", { name: "Retomar automação" }).click();
  await expect(page.getByText("Pedido #1")).toHaveCount(0);
  await page.getByRole("button", { name: "Preços", exact: true }).click();
  await expect(page.getByRole("log")).toContainText(/95/);
  await page.getByRole("button", { name: "Histórico da conversa" }).click();
  await expect(page.getByRole("dialog")).toContainText("Quais são os preços?");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Falar com atendente" }).click();
  await expect(page.getByText(/^Pedido #\d+$/)).toBeVisible();
  await page.getByRole("button", { name: "Encerrar" }).click();
  await expect(page.getByText("Nenhum pedido pendente.")).toBeVisible();

  await navigate(page, "Administração");
  await expect(page.getByText("Entregue", { exact: true })).toBeVisible();
  await expect(page.getByText(/Falha no processamento/)).toBeVisible();
  await expect(page.getByText(/Recusada pela Meta/)).toBeVisible();
  const recovery = page.getByRole("button", { name: /Reenfileirar resposta/ });
  page.once("dialog", (dialog) => dialog.dismiss());
  await recovery.click();
  await expect(recovery).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await recovery.click();
  await expect(page.getByText("Mensagem reenfileirada.")).toBeVisible();
  expect(await (await request.get(proxy + "/admin/whatsapp", { headers: auth })).json()).toMatchObject({
    outbound: expect.arrayContaining([expect.objectContaining({ version: 1, can_requeue: false })]),
  });

  await navigate(page, "Gestão do negócio");
  await expect(page.getByRole("heading", { name: "Catálogo em uso" })).toBeVisible();
  await page.getByRole("button", { name: "Editar Estabelecimento e horários" }).click();
  const profile = page.getByRole("dialog", { name: "Perfil do estabelecimento" });
  await profile.getByLabel("Nome do estabelecimento").fill("AtendeFlow Loja Fictícia");
  await profile.getByLabel("Abertura", { exact: true }).fill("09:30");
  await profile.getByText("Profissionais", { exact: true }).click();
  const team = profile.getByLabel("Profissionais (um por linha)");
  await team.fill((await team.inputValue()) + "\nRui");
  await profile.getByText("Serviços e preços", { exact: true }).click();
  await profile.getByRole("button", { name: "Adicionar serviço" }).click();
  await profile.getByLabel("Nome do serviço").filter({ visible: true }).last().fill("Pacote fictício");
  await profile.getByLabel("Preço (R$ inteiros)").filter({ visible: true }).last().fill("125");
  await profile.getByRole("button", { name: "Salvar perfil" }).click();
  await expect(profile.getByText(/Perfil salvo. Reinicie/)).toBeVisible();
  await profile.getByRole("button", { name: "Fechar" }).click();

  await navigate(page, "Personalização da IA");
  await page.getByRole("button", { name: "Editar Perguntas frequentes e políticas" }).click();
  await profile.getByRole("button", { name: "Adicionar pergunta" }).click();
  await profile.getByLabel("Formas de perguntar (uma por linha)").filter({ visible: true }).last().fill("Aceita vale fictício?");
  await profile.getByLabel("Resposta enviada ao cliente").filter({ visible: true }).last().fill("Aceitamos vale fictício.");
  await profile.getByText("Assistente e mensagens", { exact: true }).click();
  await profile.getByLabel("Apresentação e identidade da assistente").fill("Olá! Aqui é a assistente do salão.");
  const revision = page.waitForResponse((response) => response.url().endsWith("/admin/business-profile") && response.request().method() === "PUT");
  await profile.getByRole("button", { name: "Salvar perfil" }).click();
  expect((await revision).ok()).toBe(true);
  await expect(profile.getByText(/Perfil salvo. Reinicie/)).toBeVisible();
  await page.keyboard.press("Escape");
  const stored = await request.get(proxy + "/admin/business-profile", { headers: auth });
  expect(await stored.json()).toMatchObject({ profile: { catalog: {
    business_name: "AtendeFlow Loja Fictícia", professionals: expect.arrayContaining(["Rui"]),
    faqs: expect.arrayContaining([expect.objectContaining({ answer: "Aceitamos vale fictício." })]),
    voice: { greeting: "Olá! Aqui é a assistente do salão." },
  }, schedule: { opens_at: "09:30" } } });
  await page.getByRole("button", { name: "Editar Assistente e mensagens" }).click();
  await expect(profile.getByLabel("Apresentação e identidade da assistente")).toHaveValue("Olá! Aqui é a assistente do salão.");
  await page.keyboard.press("Escape");
  await navigate(page, "Conversas");
  await expect(page.getByRole("log")).toContainText("Quais são os preços?");
});

test("agenda handles loading, an error, and an empty retry", async ({ page }) => {
  let continueRequest: () => void = () => {};
  const firstResponse = new Promise<void>((resolve) => { continueRequest = resolve; });
  let requests = 0;
  await page.route("**/api/dashboard/appointments", async (route) => {
    if (++requests === 1) {
      await firstResponse;
      await route.fulfill({ status: 503, json: { detail: "Indisponível" } });
    } else await route.fulfill({ json: { appointments: [] } });
  });
  await page.goto("/");
  await page.getByLabel("Token de acesso").fill(fixtureToken);
  await page.getByRole("button", { name: "Desbloquear painel" }).click();
  await expect(page.getByText("Carregando agenda…")).toBeVisible();
  continueRequest();
  await expect(page.getByText(/Não foi possível atualizar a agenda/)).toBeVisible();
  await page.getByRole("button", { name: "Atualizar agenda" }).click();
  await expect(page.getByText("Nenhum agendamento neste dia.")).toBeVisible();
});
