export function seatLabel(status: string | undefined, offline: boolean): string {
  if (offline) return "OFFLINE";
  if (!status) return "IDLE";
  const key = status.toLowerCase();
  if (key === "completed" || key === "ok") return "DONE";
  if (key === "failed" || key === "error") return "FAILED";
  if (key === "unavailable") return "UNAVAILABLE";
  if (key === "running") return "RUNNING";
  if (key === "rejected") return "REJECTED";
  return status.toUpperCase();
}

export function formatPrice(value: number): string {
  if (value >= 100) return value.toFixed(2);
  if (value >= 1) return value.toFixed(4);
  return value.toFixed(5);
}

export function formatR(value: number): string {
  return `${value.toFixed(2)}R`;
}

export function formatPercent(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`;
}

export function formatStamp(iso: string | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function formatClock(date: Date): string {
  return `${date.toISOString().slice(11, 19)} UTC`;
}
