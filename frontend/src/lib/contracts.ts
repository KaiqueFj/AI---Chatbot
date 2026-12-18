// FastAPI response projections. Profile edit and conditional WhatsApp routes
// are also documented in docs/knowledge-base/dashboard-api.md.
export type AuthMode = "none" | "token" | "supabase";
export type Service = { name: string; price: number; minutes: number };
export type BusinessInfo = {
  business: { name: string; address: string; hours: string; professionals: string[]; services: Record<string, Service> };
  mode: "demo" | "ollama" | "openai";
  admin_auth_mode: AuthMode;
  admin_auth_required: boolean;
  customer_auth_required: boolean;
  conversation_history_enabled: boolean;
  business_profile_editor: boolean;
  whatsapp_operations: boolean;
  customer_greeting: string | null;
};

export type Appointment = {
  id: number;
  service: string;
  professional: string;
  start_at: string;
  end_at: string;
  price: number;
  status: "confirmed" | "cancelled";
};
export type AppointmentHistory = {
  appointments: (Appointment & { service_name: string })[];
  next_before_id: number | null;
};
export type Turn = { message: string; reply: string };
export type Handoff = { id: number; created_at: string; automation_paused?: boolean };
export type HandoffAction = "takeover" | "resolve" | "resume";
export type RecoveryKind = "inbound" | "outbound";
export type QueueRow = {
  id: string; state: string; category: string | null; version: number;
  created_at: string | null; updated_at: string | null; attempts: number; can_requeue: boolean;
};
export type Queue = {
  pending_inbound: number; oldest_pending_seconds: number | null; blocked_conversations: number;
  pending_outbound: number; oldest_pending_outbound_seconds: number | null;
  held_outbound: number; accepted_outbound: number; inbound: QueueRow[]; outbound: QueueRow[];
};
export type HeldReplies = { total: number; replies: { id: string; queued_at: string | null }[] };
export type Credentials = { email: string; password: string };

export const voiceLabels = {
  greeting: "Apresentação e identidade da assistente",
  fallback: "Quando a assistente não entende",
  ask_service: "Pergunta sobre o serviço",
  ask_day: "Pergunta sobre o dia",
  ask_professional: "Pergunta sobre o profissional",
  ask_slot: "Pergunta sobre o horário",
  no_availability: "Quando não há horário disponível",
  booking_proposal: "Pedido de confirmação do agendamento",
  reschedule_proposal: "Pedido de confirmação da remarcação",
  cancellation_proposal: "Pedido de confirmação do cancelamento",
  booking_success: "Mensagem após agendar",
  reschedule_success: "Mensagem após remarcar",
  cancellation_success: "Mensagem após cancelar",
};
export type VoiceField = keyof typeof voiceLabels;
export type FAQ = { questions: string[]; answer: string | null; source: "hours" | "duration" | null; service: string | null };
export type ProfileService = Service & { aliases: string[] };
export type Profile = {
  catalog: {
    business_name: string | null; address: string | null; professionals: string[];
    services: Record<string, ProfileService>; faqs: FAQ[];
    voice: Record<VoiceField, string | null> & { focused_information: boolean };
  };
  schedule: {
    weekdays: number[]; opens_at: string; closes_at: string;
    slot_minutes: number; booking_horizon_days: number;
  };
};
export type Revision = { revision: number; active_revision: number };
export type ProfileDocument = Revision & { profile: Profile };
