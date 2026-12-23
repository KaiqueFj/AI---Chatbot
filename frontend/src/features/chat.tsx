"use client";

import { dashboardBase } from "@/lib/routes";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { CredentialsForm } from "@/components/credentials";
import { Item } from "@/components/dashboard-ui";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { api, errorText, type ApiAccess } from "@/lib/api";
import type { AppointmentHistory, BusinessInfo, Turn } from "@/lib/contracts";
import { formatDay, money } from "@/lib/dates";

type Customer = { token: string; controller: AbortController };
type Identity = { session_id?: string };
type Bubble = { kind: "bot" | "user"; text: string };
const quickActions = [
  ["Preços", "Quais são os preços?"], ["Agendar", "Quero agendar"],
] as const;

function demoIdentity() {
  try {
    const base = dashboardBase();
    const key = base ? `barber-ai-session:${base}/` : "barber-ai-session";
    const id = localStorage.getItem(key) || crypto.randomUUID();
    localStorage.setItem(key, id);
    return id;
  } catch {
    return crypto.randomUUID();
  }
}

function AppointmentDialog({ close, identity, access }: { close: () => void; identity: Identity; access: ApiAccess }) {
  const [customer] = useState(() => ({ identity, access }));
  const [pageRequest, setPageRequest] = useState<{ cursor?: number }>({});
  const [pages, setPages] = useState<AppointmentHistory[]>([]);
  const [busy, setBusy] = useState(true);
  const [failed, setFailed] = useState(false);
  const next = pages.at(-1)?.next_before_id;

  useEffect(() => {
    const controller = new AbortController();
    const { identity, access } = customer;
    const signal = access.signal ? AbortSignal.any([controller.signal, access.signal]) : controller.signal;
    void api.customerAppointments({ ...identity, before_id: pageRequest.cursor }, { ...access, signal })
      .then((data) => { if (!signal.aborted) setPages((items) => [...items, data]); })
      .catch(() => { if (!signal.aborted) setFailed(true); })
      .finally(() => { if (!signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [customer, pageRequest]);

  return <Dialog title="Meus horários" onClose={close}>
    {pages.flatMap(({ appointments }) => appointments).map((appointment) => <Item key={appointment.id}
      title={`#${appointment.id} · ${appointment.service_name}`}
      detail={`${formatDay(appointment.start_at.slice(0, 10), true)} · ${appointment.start_at.slice(11, 16)} · ${appointment.professional} · ${money(appointment.price)}`}
      status={appointment.status === "confirmed" ? "Confirmado" : "Cancelado"} />)}
    <p id="history-status" role={failed ? "alert" : "status"}>{busy ? "Carregando seus horários…" :
      failed ? "Não foi possível carregar seus horários." : pages[0]?.appointments.length ? "" : "Você ainda não tem agendamentos."}</p>
    {(failed || next != null) && <Button id="history-more" disabled={busy} onClick={() => {
      setBusy(true);
      setFailed(false);
      setPageRequest({ cursor: next ?? undefined });
    }}>
      {failed ? "Tentar novamente" : "Carregar anteriores"}</Button>}
  </Dialog>;
}

function ConversationDialog({ close, identity, access }: { close: () => void; identity: Identity; access: ApiAccess }) {
  const [customer] = useState(() => ({ identity, access }));
  const [turns, setTurns] = useState<Turn[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { identity, access } = customer;
    const signal = access.signal ? AbortSignal.any([controller.signal, access.signal]) : controller.signal;
    void api.conversation(identity, { ...access, signal })
      .then((result) => { if (!signal.aborted) setTurns(result.turns); })
      .catch(() => { if (!signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [customer]);
  return <Dialog title="Histórico da conversa" onClose={close}>
    <div id="conversation-turns">{turns?.map((turn, index) => <Fragment key={index}>
      <div className="bubble user">{turn.message}</div><div className="bubble bot">{turn.reply}</div>
    </Fragment>)}</div>
    <p id="conversation-history-status" role={failed ? "alert" : "status"}>{failed ? "Não foi possível carregar o histórico." : !turns ?
      "Carregando histórico…" : !turns.length ? "Ainda não há mensagens salvas." : ""}</p>
  </Dialog>;
}

function Messages({ config, customer, onExpired, refresh }: {
  config: BusinessInfo; customer?: Customer; onExpired: () => void; refresh?: () => void;
}) {
  const [messages, setMessages] = useState<Bubble[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController>(null);
  const session = useRef<string>(null);
  const input = useRef<HTMLInputElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const [dialog, setDialog] = useState<"appointments" | "conversation">();
  const [identity, setIdentity] = useState<Identity>({});

  const name = config.business.name;
  const greeting = config.customer_greeting || `Olá! ${name} por aqui. Posso informar preços e agendar seu atendimento. Como posso ajudar?`;
  const access: ApiAccess = { token: customer?.token, signal: customer?.controller.signal, unauthorized: onExpired };
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [messages]);

  function customerIdentity(): Identity {
    if (config.customer_auth_required) return {};
    session.current ??= demoIdentity();
    return { session_id: session.current };
  }

  async function send(message: string) {
    if (pending.current || !message.trim()) return;
    const controller = new AbortController();
    pending.current = controller;
    const signal = access.signal ? AbortSignal.any([access.signal, controller.signal]) : controller.signal;
    setText("");
    setBusy(true);
    setMessages((items) => [...items, { kind: "user", text: message }]);
    let reply: string;
    try {
      const data = await api.chat({ ...customerIdentity(), message, request_id: crypto.randomUUID() }, { ...access, signal });
      reply = data.reply;
      if (!signal.aborted) refresh?.();
    } catch (error) {
      reply = errorText(error);
    } finally {
      pending.current = null;
    }
    if (signal.aborted) return;
    setMessages((items) => [...items, { kind: "bot", text: reply }]);
    setBusy(false);
    input.current?.focus();
  }

  function open(target: "appointments" | "conversation") {
    setIdentity(customerIdentity());
    setDialog(target);
  }

  return <div id="customer-chat">
    <div id="messages" role="log" aria-label="Mensagens da conversa" tabIndex={0} ref={log}>
      <div className="bubble bot">{greeting}</div>
      {messages.map((bubble, index) => <div key={index} className={"bubble " + bubble.kind}>{bubble.text}</div>)}
      {busy && <div className="bubble bot">Respondendo…</div>}
    </div>
    <div className="quick">
      {quickActions.map(([label, message]) => <Button key={label} disabled={busy} onClick={() => void send(message)}>{label}</Button>)}
      <Button aria-haspopup="dialog" onClick={() => open("appointments")}>Meus horários</Button>
      {config.conversation_history_enabled && <Button aria-haspopup="dialog" onClick={() => open("conversation")}>Histórico da conversa</Button>}
      <Button disabled={busy} onClick={() => void send("Quero falar com um atendente")}>Falar com atendente</Button>
    </div>
    <form id="form" onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); void send(text); }}>
      <input ref={input} id="message" placeholder="Digite sua mensagem…" aria-label="Mensagem" maxLength={1000}
        required autoComplete="off" value={text} onChange={(event) => setText(event.target.value)} />
      <Button id="send" type="submit" disabled={busy}>Enviar</Button>
    </form>
    {dialog === "appointments" && <AppointmentDialog identity={identity} access={access} close={() => setDialog(undefined)} />}
    {dialog === "conversation" && <ConversationDialog identity={identity} access={access} close={() => setDialog(undefined)} />}
  </div>;
}

export function TestChat({ config, refresh }: { config: BusinessInfo; refresh?: () => void }) {
  const [customer, setCustomer] = useState<Customer>();
  const current = useRef<Customer>(undefined);
  const [status, setStatus] = useState("");
  const section = useRef<HTMLElement>(null);
  const focus = useRef(false);
  const hasAccess = !config.customer_auth_required || customer;

  function signOut(expired = false) {
    if (customer !== current.current) return;
    current.current?.controller.abort();
    current.current = undefined;
    setCustomer(undefined);
    setStatus(expired ? "Acesso encerrado. Entre novamente para continuar." : "");
    focus.current = true;
  }

  useEffect(() => {
    if (focus.current) {
      section.current?.querySelector<HTMLInputElement>(hasAccess ? "#message" : "#customer-email")?.focus();
      focus.current = false;
    }
  }, [hasAccess]);

  return <section className="chat" aria-label="Chat de teste" ref={section}>
    <div className="chat-head"><div className="avatar">B</div><div><strong>{config.business.name}</strong>
      <small>Assistente virtual • ambiente de teste</small></div>
      {customer && <Button id="customer-lock" onClick={() => signOut()}>Sair da conta</Button>}
    </div>
    {hasAccess ? <Messages config={config} customer={customer} onExpired={() => signOut(true)} refresh={refresh} /> :
      <div id="customer-access"><h2>Acesso do cliente</h2><p>Entre para conversar e consultar seus horários.</p>
        <CredentialsForm mode="supabase" role="customer" initialStatus={status} onAccess={(token) => {
          const session = { token, controller: new AbortController() };
          current.current = session;
          focus.current = true;
          setCustomer(session);
        }} />
      </div>}
  </section>;
}
