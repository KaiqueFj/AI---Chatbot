"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { CalendarDays, ChartNoAxesColumn, MessagesSquare, Settings, Sparkles, Store } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CredentialsForm } from "@/components/credentials";
import { api } from "@/lib/api";
import { AdminAccess } from "@/lib/admin";
import { AgendaProvider, Agenda } from "./agenda/agenda";
import { TestChat } from "./chat";

const loading = () => <p className="panel" role="status">Carregando…</p>;
const Overview = dynamic(() => import("./overview").then((module) => module.Overview), { loading });
const HandoffQueue = dynamic(() => import("./handoffs").then((module) => module.HandoffQueue), { loading });
const BusinessSettings = dynamic(() => import("./settings/settings").then((module) => module.BusinessSettings), { loading });
const Administration = dynamic(() => import("./administration").then((module) => module.Administration), { loading });

const sections = {
  agenda: { label: "Agenda", icon: CalendarDays },
  overview: { label: "Visão geral", icon: ChartNoAxesColumn },
  conversations: { label: "Conversas", icon: MessagesSquare },
  business: { label: "Gestão do negócio", icon: Store },
  assistant: { label: "Personalização da IA", icon: Sparkles },
  admin: { label: "Administração", icon: Settings },
};
type View = keyof typeof sections;
const views = Object.keys(sections) as View[];
const modes = { demo: "Demo · sem IA", ollama: "IA · Ollama local", openai: "IA · OpenAI" };
type AdminSession = { token: string; client: QueryClient; controller: AbortController };

function queryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000, refetchOnWindowFocus: false } } });
}

export function Dashboard() {
  const [client] = useState(queryClient);
  return <QueryClientProvider client={client}><Workspace /></QueryClientProvider>;
}

function Workspace() {
  const manifest = useQuery({ queryKey: ["business"], queryFn: ({ signal }) => api.business(signal) });
  const config = manifest.data;
  const [admin, setAdmin] = useState<AdminSession>();
  const activeAdmin = useRef<AdminSession>(undefined);
  const [demoClient] = useState(queryClient);
  const [accessStatus, setAccessStatus] = useState("");
  const [view, setView] = useState<View>("agenda");
  const [menu, setMenu] = useState(false);
  const [lockedChat, setLockedChat] = useState(false);
  const [dark, setDark] = useState(false);
  const [visitedChat, setVisitedChat] = useState(false);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const lockRef = useRef<HTMLButtonElement>(null);
  const accessible = Boolean(config && (config.admin_auth_mode === "none" || admin));
  const shouldFocus = useRef<"title" | "lock" | "credentials" | null>(null);

  useEffect(() => {
    const preference = matchMedia("(prefers-color-scheme: dark)");
    const sync = () => {
      let saved: string | null = null;
      try { saved = localStorage.getItem("atendeflow-theme"); } catch {}
      const value = saved ? saved === "dark" : preference.matches;
      document.documentElement.dataset.theme = value ? "dark" : "light";
      setDark(value);
    };
    sync();
    preference.addEventListener("change", sync);
    return () => preference.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (shouldFocus.current === "title") titleRef.current?.focus();
    if (shouldFocus.current === "lock") lockRef.current?.focus();
    if (shouldFocus.current === "credentials") document.querySelector<HTMLInputElement>("#admin-form input")?.focus();
    shouldFocus.current = null;
  });

  function changeView(target: View) {
    setMenu(false);
    if (view === target) { titleRef.current?.focus(); return; }
    shouldFocus.current = "title";
    if (target === "conversations") setVisitedChat(true);
    setView(target);
  }

  function lock(expired = false) {
    if (!admin || activeAdmin.current !== admin) return;
    activeAdmin.current = undefined;
    admin.controller.abort();
    admin.client.clear();
    setAdmin(undefined);
    setView("agenda");
    setMenu(false);
    setLockedChat(false);
    setAccessStatus(expired ? "Acesso encerrado. Entre novamente para continuar." : "");
    shouldFocus.current = "credentials";
  }

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">a</span><div>
        <strong>AtendeFlow</strong><small>{config?.business.name ?? (manifest.isError ? "Falha ao conectar" : "Painel de gestão")}</small>
      </div></div>
      {accessible && <>
        <Button id="nav-toggle" aria-controls="sidebar-nav" aria-expanded={menu} onClick={() => setMenu(!menu)}>
          Menu
        </Button>
        <nav id="sidebar-nav" aria-label="Seções do painel" className={menu ? "expanded" : ""}>
          {views.map((key) => {
            const { icon: Icon, label } = sections[key];
            return <Button key={key} aria-current={view === key ? "page" : undefined} onClick={() => changeView(key)}>
              <span><Icon size={16} aria-hidden="true" /></span>{label}
            </Button>;
          })}
        </nav>
      </>}
      <div className="sidebar-footer"><Button aria-pressed={dark} onClick={() => {
        const value = !dark;
        try { localStorage.setItem("atendeflow-theme", value ? "dark" : "light"); } catch {}
        document.documentElement.dataset.theme = value ? "dark" : "light";
        setDark(value);
      }}>Tema escuro</Button></div>
    </aside>
    <main>
      <header className="topbar">
        <h1 ref={titleRef} tabIndex={-1}>{accessible ? sections[view].label : manifest.isError ? "Painel indisponível" : lockedChat ? "Conversas" : "Painel de gestão"}</h1>
        <div className="top-actions">
          <span id="mode" role="status">{config ? modes[config.mode] : manifest.isError ? "Offline" : "Conectando…"}</span>
          {admin && <Button ref={lockRef} onClick={() => lock()}>{config?.admin_auth_mode === "supabase" ? "Sair do painel" : "Bloquear painel"}</Button>}
        </div>
      </header>
      <div className="workspace">
        {manifest.isError && <section className="panel"><p role="status">Não foi possível conectar ao serviço local.</p>
          <Button onClick={() => void manifest.refetch()}>Tentar novamente</Button></section>}
        {config && !accessible && !lockedChat && <section id="admin-access" className="panel" aria-labelledby="access-title">
          <h2 id="access-title">Acesso administrativo</h2>
          <CredentialsForm mode={config.admin_auth_mode === "supabase" ? "supabase" : "token"} role="admin" initialStatus={accessStatus} onAccess={(token) => {
            shouldFocus.current = "lock";
            const session = { token, client: queryClient(), controller: new AbortController() };
            activeAdmin.current = session;
            setAdmin(session);
          }} />
          <Button id="open-locked-chat" onClick={() => { shouldFocus.current = "title"; setLockedChat(true); setVisitedChat(true); }}>Abrir chat de teste</Button>
        </section>}
        {config && <QueryClientProvider client={admin?.client ?? demoClient}>
          <AdminAccess.Provider value={{ token: admin?.token, signal: admin?.controller.signal, unauthorized: () => lock(true) }}>
            {accessible && <AgendaProvider>
              <section aria-label="Agenda" hidden={view !== "agenda"}><Agenda config={config} /></section>
              {view === "overview" && <section aria-label="Visão geral"><Overview openAgenda={() => changeView("agenda")} /></section>}
            </AgendaProvider>}
            {visitedChat && <section id={accessible ? undefined : "locked-chat"} aria-label="Conversas"
              hidden={accessible ? view !== "conversations" : !lockedChat}>
              {accessible ? <div className="page-intro"><p>Teste o atendimento e acompanhe os pedidos de ajuda humana.</p></div> :
                <Button onClick={() => { shouldFocus.current = "credentials"; setLockedChat(false); }}>Voltar ao acesso administrativo</Button>}
              <div className={accessible ? "conversation-layout" : undefined}><TestChat config={config} refresh={() => {
                const client = activeAdmin.current?.client ?? (config.admin_auth_mode === "none" ? demoClient : undefined);
                for (const queryKey of [["appointments"], ["handoffs"], ["whatsapp"]]) void client?.invalidateQueries({ queryKey });
              }} />
                {accessible && view === "conversations" && <HandoffQueue />}</div>
            </section>}
            {accessible && (view === "business" || view === "assistant") && <BusinessSettings config={config} assistant={view === "assistant"} />}
            {accessible && view === "admin" && <Administration config={config} />}
          </AdminAccess.Provider>
        </QueryClientProvider>}
      </div>
    </main>
  </div>;
}
