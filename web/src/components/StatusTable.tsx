import React, { useMemo } from "react";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";
import type { RunRow } from "../types";
import { StatusBadge } from "./StatusBadge";
import { Sparkline } from "./Sparkline";
import { Stop, Kill, Escalate, Eye } from "../icons";
import { killRun } from "../hooks/useEventStream";
import clsx from "clsx";

interface Props {
  rows: RunRow[];
  selected: number | null;
  onSelect: (run_num: number) => void;
}

const col = createColumnHelper<RunRow>();

function formatDuration(s: number): string {
  if (!s) return "—";
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}m${sec.toString().padStart(2, "0")}s`;
}

function MetricCell({
  value,
  history,
  max,
  color,
}: {
  value: number;
  history: number[];
  max: number;
  color: string;
}) {
  return (
    <div className="flex items-center gap-1 font-mono text-xs">
      <span className="w-7 text-right text-ink">{value.toFixed(0)}</span>
      <Sparkline data={history} max={max} stroke={color} width={42} height={14} />
    </div>
  );
}

export const StatusTable: React.FC<Props> = ({ rows, selected, onSelect }) => {
  const columns = useMemo(
    () => [
      col.accessor("run_num", {
        header: () => <span>ID</span>,
        cell: (ctx) => <span className="font-mono">{ctx.getValue()}</span>,
      }),
      col.accessor("pod_id", {
        header: "Pod ID",
        cell: (ctx) => (
          <span className="font-mono text-xs text-mute">
            {(ctx.getValue() ?? "—").toString().slice(0, 6)}
          </span>
        ),
      }),
      col.accessor("run_id", {
        header: "Run ID",
        cell: (ctx) => <span className="font-mono text-xs">{ctx.getValue()}</span>,
      }),
      col.accessor("status", {
        header: "Status",
        cell: (ctx) => <StatusBadge status={ctx.getValue()} />,
      }),
      col.accessor("gpu_type", {
        header: "Type",
        cell: (ctx) => {
          const row = ctx.row.original;
          if (row.gpus.length > 1) {
            return (
              <span className="text-xs font-mono">
                {row.gpus[0].name.split(" ").pop()} × {row.gpus.length}
              </span>
            );
          }
          return (
            <span className="text-xs font-mono" title={ctx.getValue()}>
              {(ctx.getValue() || "—").split(" ").pop()}
            </span>
          );
        },
      }),
      col.accessor((r) => r.cpu_pct, {
        id: "cpu",
        header: "CPU [%]",
        cell: (ctx) => (
          <MetricCell
            value={ctx.row.original.cpu_pct}
            history={ctx.row.original.cpu_history}
            max={100}
            color="#10b981"
          />
        ),
      }),
      col.accessor((r) => r.gpus, {
        id: "gpu",
        header: "GPU [%]",
        cell: (ctx) => {
          const row = ctx.row.original;
          if (row.gpus.length === 0) {
            return <span className="text-mute text-xs">—</span>;
          }
          return (
            <div className="flex flex-col gap-0.5">
              {row.gpus.map((g, i) => (
                <MetricCell
                  key={i}
                  value={g.util_pct}
                  history={row.gpu_history[i] ?? []}
                  max={100}
                  color="#f59e0b"
                />
              ))}
            </div>
          );
        },
      }),
      col.accessor((r) => r.ram_pct, {
        id: "mem",
        header: "MEM [%]",
        cell: (ctx) => {
          const row = ctx.row.original;
          if (row.gpus.length > 1) {
            // show per-GPU VRAM stacked
            return (
              <div className="flex flex-col gap-0.5">
                {row.gpus.map((g, i) => (
                  <MetricCell
                    key={i}
                    value={g.mem_pct}
                    history={[]}
                    max={100}
                    color="#ec4899"
                  />
                ))}
              </div>
            );
          }
          return (
            <MetricCell
              value={row.ram_pct}
              history={row.ram_history}
              max={100}
              color="#ec4899"
            />
          );
        },
      }),
      col.accessor((r) => r.cost_usd, {
        id: "cost",
        header: "Cost [$]",
        cell: (ctx) => (
          <span className="font-mono text-xs text-amber-300">
            {ctx.row.original.cost_usd.toFixed(2)}
          </span>
        ),
      }),
      col.accessor((r) => r.duration_s, {
        id: "duration",
        header: "Duration [min]",
        cell: (ctx) => {
          const r = ctx.row.original;
          let d = r.duration_s;
          if (!d && r.started_ts) d = Date.now() / 1000 - r.started_ts;
          return <span className="font-mono text-xs">{formatDuration(d)}</span>;
        },
      }),
      col.display({
        id: "actions",
        header: "Actions",
        cell: (ctx) => {
          const r = ctx.row.original;
          const kill = async (e: React.MouseEvent) => {
            e.stopPropagation();
            await killRun(r.run_num);
          };
          const iconBtn = "p-1 rounded hover:bg-white/5 transition";
          return (
            <div className="flex items-center gap-1 text-mute">
              <button className={iconBtn} title="View details" onClick={(e) => {
                e.stopPropagation();
                onSelect(r.run_num);
              }}>
                <Eye />
              </button>
              <button className={iconBtn} title="Stop (same as kill in Phase 1)" onClick={kill}>
                <Stop />
              </button>
              <button className={iconBtn + " text-rose-400"} title="Kill pod" onClick={kill}>
                <Kill />
              </button>
              <button className={iconBtn} title="Escalate (user-pushed)" disabled>
                <Escalate />
              </button>
            </div>
          );
        },
      }),
    ],
    [onSelect]
  );

  const table = useReactTable({
    data: rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  return (
    <div className="bg-panel border border-border rounded-md overflow-hidden h-full flex flex-col min-w-0">
      <div className="px-3 py-2 text-ink font-medium border-b border-border">
        Run Instances Status
      </div>
      <div className="overflow-auto log-scroll flex-1 min-w-0">
        <table className="text-sm w-max">
          <thead className="sticky top-0 bg-panel z-10">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="text-mute text-xs uppercase">
                {hg.headers.map((h) => (
                  <th
                    key={h.id}
                    className="px-3 py-1.5 text-left font-medium border-b border-border whitespace-nowrap"
                  >
                    {flexRender(h.column.columnDef.header, h.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => {
              const r = row.original;
              const isSel = selected === r.run_num;
              return (
                <tr
                  key={row.id}
                  onClick={() => onSelect(r.run_num)}
                  className={clsx(
                    "cursor-pointer hover:bg-white/[0.02] transition",
                    isSel && "bg-accent/10"
                  )}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td
                      key={cell.id}
                      className="px-3 py-1.5 border-b border-border/60 align-middle whitespace-nowrap"
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td
                  colSpan={11}
                  className="px-3 py-8 text-center text-mute text-sm"
                >
                  waiting for runs…
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
