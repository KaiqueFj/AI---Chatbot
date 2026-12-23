"use client";

import { useState, type ComponentProps } from "react";
import { useFieldArray, useForm, useWatch, type UseFormReturn } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { useAdmin } from "@/lib/admin";
import { api, errorText } from "@/lib/api";
import { voiceLabels, type FAQ, type Profile, type ProfileDocument, type Revision, type VoiceField } from "@/lib/contracts";
import { ProfileDetails, type ProfileSection } from "./profile-sections";

type DraftService = { serviceId: string; name: string; price: number; minutes: number; aliases: string };
type DraftFAQ = { questions: string; source: "literal" | "hours" | "duration"; answer: string; service: string };
type Draft = {
  businessName: string; address: string; professionals: string;
  schedule: Profile["schedule"]; weekdays: string[];
  services: DraftService[]; faqs: DraftFAQ[];
  voice: Record<VoiceField, string | null> & { focused_information: boolean };
};
type Editor = UseFormReturn<Draft>;
const days = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];
const lines = (value: string) => value.split("\n").map((line) => line.trim()).filter(Boolean);
const optional = (value: string | null) => value?.trim() || null;
const pendingActivation = ({ revision, active_revision }: Revision) => revision === active_revision ? "" :
  "Perfil salvo. Reinicie o painel e o serviço local do WhatsApp para aplicar.";

function draftOf({ catalog, schedule }: Profile): Draft {
  return {
    businessName: catalog.business_name ?? "", address: catalog.address ?? "", professionals: catalog.professionals.join("\n"),
    schedule, weekdays: schedule.weekdays.map(String), voice: catalog.voice,
    services: Object.entries(catalog.services).map(([serviceId, service]) => ({ ...service, serviceId, aliases: service.aliases.join("\n") })),
    faqs: catalog.faqs.map((faq) => ({ questions: faq.questions.join("\n"), source: faq.source ?? "literal",
      answer: faq.answer ?? "", service: faq.service ?? "" })),
  };
}

function profileOf(draft: Draft): Profile {
  const faqs: FAQ[] = draft.faqs.map((faq) => ({
    questions: lines(faq.questions), source: faq.source === "literal" ? null : faq.source,
    answer: faq.source === "literal" ? optional(faq.answer) : null,
    service: faq.source === "duration" ? optional(faq.service) : null,
  }));
  const services = Object.fromEntries(draft.services.map(({ serviceId, aliases, name, price, minutes }) =>
    [serviceId, { name: name.trim(), price, minutes, aliases: lines(aliases) }]));
  return {
    catalog: {
      business_name: optional(draft.businessName), address: optional(draft.address), professionals: lines(draft.professionals),
      faqs, services, voice: {
        ...draft.voice,
        ...Object.fromEntries((Object.keys(voiceLabels) as VoiceField[]).map((key) => [key, optional(draft.voice[key])])),
      },
    },
    schedule: { ...draft.schedule, weekdays: draft.weekdays.map(Number).sort((a, b) => a - b) },
  };
}

function Input({ label, ...props }: ComponentProps<"input"> & { label: string }) {
  return <label className="profile-field">{label}<input {...props} /></label>;
}
function Text({ label, ...props }: ComponentProps<"textarea"> & { label: string }) {
  return <label className="profile-field">{label}<textarea {...props} /></label>;
}

function OpeningHours({ form, open }: { form: Editor; open: boolean }) {
  const { register } = form;
  return <ProfileDetails section="settings" open={open}>
    <Input label="Nome do estabelecimento" maxLength={80} {...register("businessName")} />
    <Input label="Endereço para informar aos clientes" maxLength={200} {...register("address")} />
    <fieldset className="profile-weekdays"><legend>Dias de atendimento</legend>
      {days.map((day, index) => <label key={day}><input type="checkbox" value={index} {...register("weekdays")} />{day}</label>)}
    </fieldset>
    <div className="profile-columns">
      <Input label="Abertura" type="time" required {...register("schedule.opens_at")} />
      <Input label="Fechamento" type="time" required {...register("schedule.closes_at")} />
      <Input label="Intervalo entre horários (min)" type="number" min={1} max={1440} required {...register("schedule.slot_minutes", { valueAsNumber: true })} />
      <Input label="Antecedência máxima (dias)" type="number" min={0} max={365} required {...register("schedule.booking_horizon_days", { valueAsNumber: true })} />
    </div>
  </ProfileDetails>;
}

function Services({ form, open, onError }: { form: Editor; open: boolean; onError: (message: string) => void }) {
  const { register, control, getValues } = form;
  const { fields, append, remove } = useFieldArray({ control, name: "services" });
  const services = useWatch({ control, name: "services" });
  const [added, setAdded] = useState("");
  function add() {
    const id = "servico_" + crypto.randomUUID().replaceAll("-", "").slice(0, 24);
    setAdded(id);
    append({ serviceId: id, name: "", price: 0, minutes: 30, aliases: "" }, { focusName: `services.${fields.length}.name` });
  }
  function drop(index: number, id: string) {
    if (getValues("faqs").some((faq) => faq.source === "duration" && faq.service === id)) {
      onError("Altere as perguntas vinculadas a este serviço antes de removê-lo.");
      return;
    }
    remove(index);
  }
  return <ProfileDetails section="services" open={open}>
    <div>{fields.map((field, index) => <ProfileDetails key={field.id} title={services[index]?.name || "Novo serviço"} open={field.serviceId === added || undefined}>
      <Input label="Nome do serviço" maxLength={80} required {...register(`services.${index}.name`)} />
      <div className="profile-columns">
        <Input label="Preço (R$ inteiros)" type="number" min={0} max={1_000_000} required {...register(`services.${index}.price`, { valueAsNumber: true })} />
        <Input label="Duração (min)" type="number" min={1} max={1440} required {...register(`services.${index}.minutes`, { valueAsNumber: true })} />
      </div>
      <Text label="Outros nomes (um por linha)" rows={2} {...register(`services.${index}.aliases`)} />
      <Button onClick={() => drop(index, field.serviceId)}>Remover serviço</Button>
    </ProfileDetails>)}</div>
    <Button onClick={add}>Adicionar serviço</Button>
  </ProfileDetails>;
}

function Questions({ form, open }: { form: Editor; open: boolean }) {
  const { register, control, setValue } = form;
  const { fields, append, remove } = useFieldArray({ control, name: "faqs" });
  const faqs = useWatch({ control, name: "faqs" });
  const services = useWatch({ control, name: "services" });
  const [added, setAdded] = useState<number>();
  return <ProfileDetails section="faq" open={open}>
    <p>Use respostas prontas para informar políticas como pagamentos, atrasos e cancelamentos.</p>
    <div>{fields.map((field, index) => {
      const faq = faqs[index];
      return <ProfileDetails key={field.id} title={lines(faq?.questions ?? "")[0] ?? "Nova pergunta"} open={added === index || undefined}>
        <Text label="Formas de perguntar (uma por linha)" rows={3} required {...register(`faqs.${index}.questions`)} />
        <label className="profile-field">Como responder
          <select {...register(`faqs.${index}.source`, { onChange: () => {
            setValue(`faqs.${index}.answer`, "");
            setValue(`faqs.${index}.service`, "");
          } })}>
            <option value="literal">Resposta escrita</option>
            <option value="hours">Horários do estabelecimento</option>
            <option value="duration">Duração de um serviço</option>
          </select>
        </label>
        {faq?.source === "literal" && <Text label="Resposta enviada ao cliente" rows={3} maxLength={1000} required {...register(`faqs.${index}.answer`)} />}
        {faq?.source === "duration" && <label className="profile-field">Serviço
          <select required value={faq.service} onChange={(event) => setValue(`faqs.${index}.service`, event.target.value)}>
            <option value="">Selecione um serviço</option>
            {services.map((service) => <option key={service.serviceId} value={service.serviceId}>{service.name || "Novo serviço"}</option>)}
          </select>
        </label>}
        <Button onClick={() => { remove(index); setAdded(undefined); }}>Remover pergunta</Button>
      </ProfileDetails>;
    })}</div>
    <Button onClick={() => {
      setAdded(fields.length);
      append({ questions: "", source: "literal", answer: "", service: "" }, { focusName: `faqs.${fields.length}.questions` });
    }}>Adicionar pergunta</Button>
  </ProfileDetails>;
}

export function ProfileForm({ document, selected, onSaved }: {
  document: ProfileDocument; selected: ProfileSection; onSaved: (status: string) => void;
}) {
  const form = useForm<Draft>({ defaultValues: draftOf(document.profile) });
  const { register, handleSubmit, formState: { isSubmitting } } = form;
  const [revision, setRevision] = useState(document.revision);
  const [status, setStatus] = useState(pendingActivation(document));
  const [failed, setFailed] = useState(false);
  const admin = useAdmin();

  function onError(message: string) { setFailed(true); setStatus(message); }
  const save = handleSubmit(async (draft) => {
    setStatus("Salvando…");
    setFailed(false);
    try {
      const result = await api.saveProfile({ ...profileOf(draft), revision }, admin);
      if (admin.signal?.aborted) return;
      setRevision(result.revision);
      const feedback = pendingActivation(result) || "Perfil atualizado.";
      setStatus(feedback);
      onSaved(feedback);
    } catch (error) {
      if (!admin.signal?.aborted) onError(errorText(error));
    }
  });

  return <form onSubmit={save} onInvalidCapture={(event) => {
    let section = (event.target as HTMLElement).parentElement;
    while (section && section !== event.currentTarget) {
      if (section instanceof HTMLDetailsElement) section.open = true;
      section = section.parentElement;
    }
    onError("Confira o campo indicado antes de salvar.");
  }}>
    <div inert={isSubmitting}>
      <OpeningHours form={form} open={selected === "settings"} />
      <ProfileDetails section="professionals" open={selected === "professionals"}>
        <Text label="Profissionais (um por linha)" rows={4} required {...register("professionals")} />
      </ProfileDetails>
      <Services form={form} open={selected === "services"} onError={onError} />
      <Questions form={form} open={selected === "faq"} />
      <ProfileDetails section="voice" open={selected === "voice"}>
        <p>Deixe em branco para usar a mensagem padrão. Os pedidos de confirmação continuam obrigatórios.</p>
        {(Object.keys(voiceLabels) as VoiceField[]).map((key) =>
          <Text key={key} label={voiceLabels[key]} rows={2} maxLength={240} {...register(`voice.${key}`)} />)}
        <label><input type="checkbox" {...register("voice.focused_information")} />Responder apenas aos tópicos solicitados no chat de teste</label>
      </ProfileDetails>
    </div>
    <div className="profile-actions"><Button type="submit" disabled={isSubmitting}>Salvar perfil</Button></div>
    {status && <p id="business-profile-status" role={failed ? "alert" : "status"}>{status}</p>}
  </form>;
}
