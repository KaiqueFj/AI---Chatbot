import type { ComponentProps } from "react";

// shadcn/ui Button pattern with the approved dashboard's tokens and sizing.
export function Button({ className = "", type = "button", ...props }: ComponentProps<"button">) {
  return <button data-slot="button" type={type} className={"inline-flex items-center justify-center " + className} {...props} />;
}
