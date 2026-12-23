"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Intro, Item, Panel } from "@/components/dashboard-ui";
import { Button } from "@/components/ui/button";
import { useAdmin } from "@/lib/admin";
import { api, errorText } from "@/lib/api";
import type { BusinessInfo, QueueRow, RecoveryKind } from "@/lib/contracts";
import { formatInstant } from "@/lib/dates";

const states: Record<string, string> = {
  queued: "Na fila", sending: "Enviando", accepted: "Aceita pela Meta", sent: "Enviada",
  delivered: "Entregue", read: "Lida", held: "Retida", failed: "Falhou", cancelled: "Cancelada pelo atendimento",
};
const failures: Record<string, string> = {
  processing_error: "Falha no processamento", interrupted: "Processamento interrompido",
  receipt_conflict: "Conflito de processamento", unsupported_type: "Tipo não suportado",
  meta_delivery_failed: "Falha de entrega informada pela Meta", transient: "Falha temporária",
  retry_exhausted: "Limite de tentativas atingido", provider_rejected: "Recusada pela Meta",
  expired: "Janela de atendimento expirada", invalid_reply: "Resposta ou destino inválido",
  unknown_window: "Janela de atendimento indisponível", correlation_conflict: "Identificador de envio conflitante",
};

function age(value: number | null) {
  return value === null ? "" : " (mais antiga: " + (value < 60 ? "menos de 1 min" : Math.floor(value / 60) + " min") + ")";
}

function Operations() {
  const admin = useAdmin();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["whatsapp", "operations"], queryFn: ({ signal }) => api.queue({ ...admin, signal }) });
  const recovery = useMutation({
    mutationFn: ({ kind, row }: { kind: RecoveryKind; row: QueueRow }) => api.requeue({ kind, id: row.id, version: row.version }, admin),
    onSettled: () => client.invalidateQueries({ queryKey: ["whatsapp"] }),
  });
  const data = query.data;

  function entry(row: QueueRow, kind: RecoveryKind) {
    const subject = kind === "inbound" ? "Mensagem" : "Resposta";
    const detail = [
      "Criada em " + formatInstant(row.created_at),
      "Atualizada em " + formatInstant(row.updated_at),
      "Tentativas " + row.attempts,
      row.category ? failures[row.category] : undefined,
    ].filter(Boolean).join(" · ");
    return <Item key={row.id} title={subject + " #" + row.id} detail={detail} status={states[row.state]}>
      {row.can_requeue && <Button disabled={recovery.isPending} aria-label={"Reenfileirar " + subject.toLowerCase() + " " + row.id}
        onClick={() => { if (window.confirm("Reenfileirar esta mensagem?")) recovery.mutate({ kind, row }); }}>Reenfileirar</Button>}
    </Item>;
  }

  return <Panel>
    <div className="admin-heading"><h2>Fila do WhatsApp</h2>
      <Button disabled={query.isFetching || recovery.isPending} onClick={() => void query.refetch()}>Atualizar</Button></div>
    {query.isPending && <p role="status">Carregando…</p>}
    {query.isError && <p role="alert">Não foi possível atualizar as mensagens do WhatsApp.</p>}
    {data && <>
      <p>{data.pending_inbound} mensagens pendentes na entrada{age(data.oldest_pending_seconds)} · {data.blocked_conversations} conversas bloqueadas · {data.pending_outbound} respostas pendentes na saída{age(data.oldest_pending_outbound_seconds)} · {data.held_outbound} respostas retidas · {data.accepted_outbound} aceitas pela Meta</p>
      <h3>Falhas de processamento</h3>
      {data.inbound.length ? data.inbound.map((row) => entry(row, "inbound")) : <p>Nenhuma falha de entrada.</p>}
      <h3>Respostas do WhatsApp</h3>
      {data.outbound.length ? data.outbound.map((row) => entry(row, "outbound")) : <p>Nenhuma resposta registrada.</p>}
    </>}
    {recovery.isSuccess && <p role="status" className="feedback">Mensagem reenfileirada.</p>}
    {recovery.isError && <p role="alert" className="feedback">{errorText(recovery.error)}</p>}
  </Panel>;
}

function HeldReplies() {
  const admin = useAdmin();
  const query = useQuery({ queryKey: ["whatsapp", "held"], queryFn: ({ signal }) => api.heldReplies({ ...admin, signal }) });
  const data = query.data;
  return <Panel>
    <div className="admin-heading"><h2>Respostas do WhatsApp</h2>
      <Button disabled={query.isFetching} onClick={() => void query.refetch()}>Atualizar</Button></div>
    {query.isPending && <p role="status">Carregando…</p>}
    {query.isError && <p role="alert">Não foi possível atualizar as mensagens do WhatsApp.</p>}
    {data && <><p role="status">{data.total === 0 ? "Nenhuma resposta retida." :
      data.replies.length < data.total ? `Mostrando ${data.replies.length} de ${data.total} respostas retidas.` :
      data.total === 1 ? "1 resposta retida." : data.total + " respostas retidas."}</p>
      {data.replies.map((row) => <Item key={row.id} title={"Resposta #" + row.id}
        detail={formatInstant(row.queued_at)} status="Retida" />)}</>}
  </Panel>;
}

export function Administration({ config }: { config: BusinessInfo }) {
  return <>
    <Intro>Acompanhe o ambiente e diagnostique a fila de mensagens.</Intro>
    {config.admin_auth_mode === "none" ? <Panel><h2>Fila do WhatsApp</h2><p>Disponível com acesso administrativo configurado.</p></Panel> :
      config.whatsapp_operations ? <Operations /> : <HeldReplies />}
  </>;
}
