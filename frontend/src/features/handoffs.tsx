"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Item, Panel } from "@/components/dashboard-ui";
import { Button } from "@/components/ui/button";
import { useAdmin } from "@/lib/admin";
import { api, errorText } from "@/lib/api";
import type { HandoffAction } from "@/lib/contracts";
import { formatInstant } from "@/lib/dates";

export function HandoffQueue() {
  const admin = useAdmin();
  const client = useQueryClient();
  const queue = useQuery({ queryKey: ["handoffs"], queryFn: ({ signal }) => api.handoffs({ ...admin, signal }) });
  const action = useMutation({
    mutationFn: ({ kind, id }: { kind: HandoffAction; id: number }) => api.handoff(kind, id, admin),
    onSettled: () => client.invalidateQueries({ queryKey: ["handoffs"] }),
  });

  return <Panel>
      <div className="admin-heading"><h2>Fila de atendimento</h2>
        <Button disabled={queue.isFetching || action.isPending} onClick={() => { action.reset(); void queue.refetch(); }}>Atualizar</Button></div>
      {queue.isPending && <p role="status">Carregando…</p>}
      {queue.isError && <p role="alert">Não foi possível atualizar a fila.</p>}
      {queue.isSuccess && !queue.data.requests.length && <p>Nenhum pedido pendente.</p>}
      {queue.data?.requests.map(({ id, created_at, automation_paused: paused }) =>
        <Item key={id} title={"Pedido #" + id} detail={formatInstant(created_at)} status={paused ? "Automação pausada" : "Pendente"}>
          <div className="handoff-actions">
            {paused === false && <Button disabled={action.isPending} onClick={() => action.mutate({ kind: "takeover", id })}>Assumir atendimento</Button>}
            <Button disabled={action.isPending} onClick={() => action.mutate({ kind: paused ? "resume" : "resolve", id })}>
              {paused ? "Retomar automação" : "Encerrar"}
            </Button>
          </div>
        </Item>)}
      {action.isError && <p className="feedback" role="alert">{errorText(action.error)}</p>}
    </Panel>;
}
