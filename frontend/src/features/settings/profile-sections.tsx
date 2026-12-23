import type { ReactNode } from "react";

export const cards = {
  settings: ["Estabelecimento e horários", "Nome, endereço e regras de disponibilidade."],
  services: ["Serviços e preços", "Catálogo, duração e valor dos atendimentos."],
  professionals: ["Profissionais", "Equipe que aparece nas opções de agendamento."],
  faq: ["Perguntas frequentes e políticas", "Respostas aprovadas para as dúvidas dos clientes."],
  voice: ["Assistente e mensagens", "Saudação, confirmações e estilo de resposta."],
} as const;
export type ProfileSection = keyof typeof cards;

export function ProfileDetails({ section, title, open, children }: {
  section?: ProfileSection; title?: string; open?: boolean; children: ReactNode;
}) {
  return <details open={open}>
    <summary>{section ? cards[section][0] : title}</summary>
    <div className="profile-section">{children}</div>
  </details>;
}
