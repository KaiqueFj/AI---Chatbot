import { dashboardBase } from "@/lib/routes";
import type {
  Appointment, AppointmentHistory, BusinessInfo, Credentials, Handoff, HandoffAction,
  HeldReplies, Profile, ProfileDocument, Queue, RecoveryKind, Revision, Turn,
} from "./contracts";
import type { DashboardRoute, dashboardRoutes } from "./routes";

type Method<R extends DashboardRoute> = (typeof dashboardRoutes)[R][number];
type Access = { token?: string; signal?: AbortSignal; unauthorized?: () => void };

export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

async function request<T, R extends DashboardRoute = DashboardRoute>(
  path: R, access: Access = {},
  options: { method?: Method<R>; body?: unknown; query?: URLSearchParams } = {},
): Promise<T> {
  const headers = new Headers();
  if (access.token) headers.set("Authorization", "Bearer " + access.token);
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  const query = options.query ? "?" + options.query : "";
  let response: Response;
  try {
    response = await fetch(dashboardBase() + "/api/dashboard/" + path + query, {
      method: options.method ?? "GET", headers, signal: access.signal,
      cache: "no-store", redirect: "error", credentials: "omit",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch (error) {
    if (access.signal?.aborted) throw error;
    throw new ApiError(0, "Não foi possível conectar ao painel. Tente novamente.");
  }
  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null);
    if (access.token && [401, 403].includes(response.status)) access.unauthorized?.();
    throw new ApiError(response.status, typeof body?.detail === "string" ? body.detail : "Não foi possível concluir a solicitação.");
  }
  return response.status === 204 ? undefined as T : response.json();
}

export const api = {
  business: (signal?: AbortSignal) => request<BusinessInfo>("business", { signal }),
  access: (token: string) => request<void>("admin/access", { token }),
  signIn: (role: "admin" | "customer", body: Credentials, signal?: AbortSignal) =>
    request<{ access_token: string }>(role + "/sign-in" as "admin/sign-in" | "customer/sign-in", { signal }, { method: "POST", body }),
  appointments: (access: Access) => request<{ appointments: Appointment[] }>("appointments", access),
  handoffs: (access: Access) => request<{ requests: Handoff[] }>("handoffs", access),
  handoff: (action: HandoffAction, ticket_id: number, access: Access) =>
    request<void>(`handoffs/${action}`, access, { method: "POST", body: { ticket_id } }),
  profile: (access: Access) => request<ProfileDocument>("admin/business-profile", access),
  saveProfile: (body: Profile & { revision: number }, access: Access) =>
    request<Revision>("admin/business-profile", access, { method: "PUT", body }),
  queue: (access: Access) => request<Queue>("admin/whatsapp", access),
  heldReplies: (access: Access) => request<HeldReplies>("admin/whatsapp-held", access),
  requeue: (body: { kind: RecoveryKind; id: string; version: number }, access: Access) =>
    request<void>("admin/whatsapp/requeue", access, { method: "POST", body }),
  async chat(body: { message: string; request_id: string; session_id?: string }, access: Access) {
    const send = () => request<{ reply: string }>("chat", access, { method: "POST", body });
    try {
      return await send();
    } catch (error) {
      if (error instanceof ApiError && error.status === 0) return send();
      throw error;
    }
  },
  customerAppointments: (body: { session_id?: string; before_id?: number }, access: Access) =>
    request<AppointmentHistory>("customer/appointments", access, { method: "POST", body }),
  conversation: (body: { session_id?: string }, access: Access) =>
    request<{ turns: Turn[] }>("customer/conversation", access, { method: "POST", body }),
};

export const errorText = (error: unknown) => error instanceof ApiError ? error.message : "Não foi possível concluir a solicitação.";
export type ApiAccess = Access;
