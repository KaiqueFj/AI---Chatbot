import { expect, test } from "@playwright/test";
import { auth, demoSession, navigate, proxy, unlock } from "./helpers";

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
