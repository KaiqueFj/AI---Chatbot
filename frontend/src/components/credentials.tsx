"use client";

import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiError, api } from "@/lib/api";
import { Button } from "./ui/button";

const credentials = z.object({ email: z.email().max(254), password: z.string().min(1).max(1024) });
const signInErrors: Record<number, string> = {
  401: "E-mail ou senha inválidos.",
  429: "Muitas tentativas. Aguarde e tente novamente.",
  503: "O serviço de autenticação está indisponível. Tente novamente.",
};

export function CredentialsForm({ mode, role, onAccess, initialStatus = "" }: {
  mode: "token" | "supabase"; role: "admin" | "customer";
  onAccess: (token: string) => void; initialStatus?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(initialStatus);
  const isToken = mode === "token";
  const prefix = role === "admin" ? "admin" : "customer";
  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    let token = String(fields.get("token") ?? "").trim();
    const values = credentials.safeParse({ email: String(fields.get("email") ?? "").trim(), password: fields.get("password") });
    const secret = form.elements.namedItem(isToken ? "token" : "password");
    if (secret instanceof HTMLInputElement) secret.value = "";
    if (isToken ? !token : !values.success) {
      setStatus(isToken ? "Informe o token de acesso." : "Informe o e-mail e a senha.");
      return;
    }
    setBusy(true);
    setStatus(isToken ? "Validando acesso…" : "Entrando…");
    try {
      if (isToken) {
        await api.access(token);
      } else if (values.success) {
        token = (await api.signIn(role, values.data)).access_token;
        if (!token) throw new Error("Resposta de autenticação inválida.");
      }
      onAccess(token);
    } catch (error) {
      const code = error instanceof ApiError ? error.status : 0;
      if (isToken) setStatus(code === 401 ? "Token de acesso inválido." : "Não foi possível validar o acesso.");
      else if (role === "admin" && code === 403) setStatus("Esta conta não tem acesso administrativo.");
      else setStatus(signInErrors[code] ?? (code === 403 && error instanceof ApiError ? error.message : "Não foi possível entrar."));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <form id={prefix + "-form"} method="post" autoComplete={isToken ? "off" : undefined} onSubmit={signIn}>
      {isToken ? <div className="admin-fields">
        <label htmlFor="admin-token">Token de acesso</label>
        <input id="admin-token" name="token" type="password" required autoComplete="off" spellCheck={false} />
      </div> : <div className="admin-fields">
        <label htmlFor={prefix + "-email"}>E-mail</label>
        <input id={prefix + "-email"} name="email" type="email" minLength={3} maxLength={254} autoComplete="email" required />
        <label htmlFor={prefix + "-password"}>Senha</label>
        <input id={prefix + "-password"} name="password" type="password" maxLength={1024} autoComplete="current-password" required />
      </div>}
      <Button className="primary" type="submit" id={prefix + "-unlock"} disabled={busy}>{isToken ? "Desbloquear painel" : "Entrar"}</Button>
    </form>
    <p id={prefix + "-access-status"} role="status">{status}</p>
  </>;
}
