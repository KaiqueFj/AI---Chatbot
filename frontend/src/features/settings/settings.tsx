"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Intro, Item, Panel } from "@/components/dashboard-ui";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useAdmin } from "@/lib/admin";
import { api, errorText } from "@/lib/api";
import type { BusinessInfo } from "@/lib/contracts";
import { money } from "@/lib/dates";
import { ProfileForm } from "./profile-form";
import { cards, type ProfileSection } from "./profile-sections";

function Editor({ selected, close, onSaved }: { selected: ProfileSection; close: () => void; onSaved: (feedback: string) => void }) {
  const admin = useAdmin();
  const profile = useQuery({ queryKey: ["profile"], queryFn: ({ signal }) => api.profile({ ...admin, signal }),
    staleTime: 0, gcTime: 0 });
  return <Dialog className="profile-dialog" title="Perfil do estabelecimento" onClose={close}
    description="As mudanças são aplicadas após reiniciar os serviços locais.">
    {profile.isPending && <p role="status">Carregando perfil…</p>}
    {profile.isError && <><p role="alert">{errorText(profile.error)}</p><Button onClick={() => void profile.refetch()}>Tentar novamente</Button></>}
    {profile.data && <ProfileForm document={profile.data} selected={selected} onSaved={onSaved} />}
  </Dialog>;
}

export function BusinessSettings({ config, assistant }: { config: BusinessInfo; assistant: boolean }) {
  const [selected, setSelected] = useState<ProfileSection>();
  const [feedback, setFeedback] = useState("");
  const sections: ProfileSection[] = assistant ? ["faq", "voice"] : ["settings", "services", "professionals"];
  return <section aria-label={assistant ? "Personalização da IA" : "Gestão do negócio"}>
    <Intro>{assistant ? "Defina as mensagens e informações usadas no atendimento." : "Organize o catálogo, a equipe e os horários de atendimento."}</Intro>
    {config.business_profile_editor ? <div className="settings-grid">
      {sections.map((section) => <article className="panel settings-card" key={section}>
        <div><h2>{cards[section][0]}</h2><p>{cards[section][1]}</p></div>
        <Button aria-label={"Editar " + cards[section][0]} aria-haspopup="dialog" onClick={() => setSelected(section)}>Editar</Button>
      </article>)}
    </div> : <p className="panel">A edição do perfil está indisponível neste ambiente.</p>}
    {!assistant && <Panel className="active-catalog"><h2>Catálogo em uso</h2>
      {Object.entries(config.business.services).map(([id, entry]) => <Item key={id} title={entry.name}
        detail={entry.minutes + " min"} status={money(entry.price)} />)}
    </Panel>}
    {feedback && <p className="feedback" role="status">{feedback}</p>}
    {selected && <Editor selected={selected} close={() => setSelected(undefined)} onSaved={setFeedback} />}
  </section>;
}
