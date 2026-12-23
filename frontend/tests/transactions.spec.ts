import { expect, test } from "@playwright/test";
import { listen } from "./helpers";

test("chat confirms, replays, reschedules and cancels a booking", async ({ request }, { project }) => {
  test.skip(project.name !== "desktop", "Shared HTTP contract");
  const session_id = crypto.randomUUID();
  async function post(path: string, data = {}) {
    // The root profile-edit test requires a restart before another write. Use an independent shop.
    const response = await request.post(listen.dashboard + "/t/alpha/api/dashboard" + path, {
      headers: { Origin: listen.dashboard }, data: { session_id, ...data },
    });
    expect(response.ok()).toBeTruthy();
    return response.json();
  }
  const say = (message: string, request_id = crypto.randomUUID()) => post("/chat", { message, request_id });
  const rows = async () => (await post("/customer/appointments")).appointments;
  const date = new Date(new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" }));
  date.setUTCDate(date.getUTCDate() + 14 + (9 - date.getUTCDay()) % 7);
  const day = date.toISOString().slice(0, 10);
  await say(`corte feminino ${day} 10h com John`);
  expect(await rows()).toEqual([]);
  const key = crypto.randomUUID();
  const confirmation = await say("sim", key);
  expect(await say("sim", key)).toEqual(confirmation);
  const booked = await rows();
  expect(booked).toHaveLength(1);
  expect(booked[0]).toMatchObject({ status: "confirmed", start_at: day + "T10:00:00" });
  await say("reagendar #" + booked[0].id);
  await say(day + " 14h com John");
  expect(await rows()).toEqual(booked);
  await say("sim");
  const moved = await rows();
  expect(moved[0]).toMatchObject({ status: "confirmed", start_at: day + "T14:00:00" });
  await say("cancelar #" + moved[0].id);
  expect(await rows()).toEqual(moved);
  await say("sim");
  expect((await rows())[0]).toMatchObject({ id: moved[0].id, status: "cancelled" });
});
