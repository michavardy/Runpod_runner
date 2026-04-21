import React from "react";
import clsx from "clsx";

export const statusColor = (s: string): string => {
  switch (s) {
    case "running":
      return "bg-emerald-500/20 text-emerald-300 border-emerald-500/40";
    case "success":
      return "bg-green-500/20 text-green-300 border-green-500/40";
    case "failed":
      return "bg-red-500/20 text-red-300 border-red-500/40";
    case "error":
      return "bg-rose-500/20 text-rose-300 border-rose-500/40";
    case "waiting":
      return "bg-slate-500/20 text-slate-300 border-slate-500/40";
    case "loading":
    case "packaging":
    case "uploading":
    case "installing":
    case "downloading":
      return "bg-amber-500/20 text-amber-300 border-amber-500/40";
    case "stuck":
      return "bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/40";
    case "stopped":
      return "bg-zinc-500/20 text-zinc-300 border-zinc-500/40";
    default:
      return "bg-slate-500/20 text-slate-300 border-slate-500/40";
  }
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => (
  <span
    className={clsx(
      "inline-flex px-2 py-0.5 rounded text-[11px] font-semibold uppercase tracking-wide border",
      statusColor(status)
    )}
  >
    {status}
  </span>
);
