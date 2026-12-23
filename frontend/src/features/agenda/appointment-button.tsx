import { Button } from "@/components/ui/button";
import type { Appointment, Service } from "@/lib/contracts";

export const appointmentStatus = (row: Appointment) => row.status === "cancelled" ? "Cancelado" : "Confirmado";
export const serviceName = (row: Appointment, services: Record<string, Service>) =>
  Object.hasOwn(services, row.service) ? services[row.service].name : row.service;

export function AppointmentButton({ row, services, onOpen, showEnd = false }: {
  row: Appointment; services: Record<string, Service>; onOpen: (row: Appointment) => void; showEnd?: boolean;
}) {
  const time = row.start_at.slice(11, 16);
  const name = serviceName(row, services);
  const status = appointmentStatus(row);
  return <Button className="appointment" data-status={row.status}
    aria-label={[name, row.professional, time, status].join(", ")} aria-haspopup="dialog" onClick={() => onOpen(row)}>
    <span className="appointment-time">{time}{showEnd && " – " + row.end_at.slice(11, 16)}</span>
    <strong>{name}</strong><small>{row.professional}</small><small className="appointment-status">{status}</small>
  </Button>;
}
