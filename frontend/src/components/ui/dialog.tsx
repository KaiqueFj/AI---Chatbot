"use client";

import * as DialogPrimitive from "@radix-ui/react-dialog";
import { useState } from "react";
import { Button } from "./button";

export function Dialog({ title, children, onClose, className = "", description }: {
  title: string; children: React.ReactNode; onClose: () => void; className?: string; description?: string;
}) {
  const descriptionProps = description ? {} : { "aria-describedby": undefined };
  const [opener] = useState(() => typeof document === "undefined" ? null : document.activeElement);
  return <DialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose(); }}>
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="dialog-overlay" />
      <DialogPrimitive.Content className={"history-dialog " + className} {...descriptionProps}
        onCloseAutoFocus={(event) => {
          // Radix has no Trigger here because each feature can open this dialog from several buttons.
          event.preventDefault();
          if (opener instanceof HTMLElement && opener.isConnected && !opener.closest("[hidden]")) opener.focus();
        }}>
        <div className="history-header">
          <DialogPrimitive.Title>{title}</DialogPrimitive.Title>
          <DialogPrimitive.Close asChild><Button>Fechar</Button></DialogPrimitive.Close>
        </div>
        {description && <DialogPrimitive.Description>{description}</DialogPrimitive.Description>}
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}
