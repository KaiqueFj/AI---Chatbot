import type { ComponentProps, ReactNode } from "react";

export function Panel({ className = "", ...props }: ComponentProps<"section">) {
  return <section className={"panel " + className} {...props} />;
}

export function Intro({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div className="page-intro"><p>{children}</p>{action}</div>;
}

export function Item({ title, detail, status, children }: {
  title: string; detail: string; status?: string; children?: ReactNode;
}) {
  return <div className="item">
    <div><strong>{title}</strong><small>{detail}</small></div>
    {status && <span className="status">{status}</span>}
    {children}
  </div>;
}
