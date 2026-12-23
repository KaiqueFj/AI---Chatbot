// One allowlist for the browser client and the loopback proxy.
export const dashboardRoutes = {
  "business": ["GET"],
  "admin/access": ["GET"],
  "admin/sign-in": ["POST"],
  "customer/sign-in": ["POST"],
  "appointments": ["GET"],
  "chat": ["POST"],
  "customer/appointments": ["POST"],
  "customer/conversation": ["POST"],
  "handoffs": ["GET"],
  "handoffs/resolve": ["POST"],
  "handoffs/takeover": ["POST"],
  "handoffs/resume": ["POST"],
  "admin/business-profile": ["GET", "PUT"],
  "admin/whatsapp": ["GET"],
  "admin/whatsapp-held": ["GET"],
  "admin/whatsapp/requeue": ["POST"],
} as const;

export type DashboardRoute = keyof typeof dashboardRoutes;

export const tenantSlug = /^[a-z][a-z0-9-]{0,30}$/;

export function dashboardBase() {
  const path = window.location.pathname;
  if (path === "/") return "";
  const [, prefix, slug, ...rest] = path.split("/");
  if (prefix !== "t" || !slug || !tenantSlug.test(slug) || (rest.length && rest.join("/") !== "")) {
    throw new Error("Invalid dashboard path");
  }
  return "/t/" + slug;
}
