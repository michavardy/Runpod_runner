import React, { useState } from "react";
import clsx from "clsx";
import type { RunRow } from "../types";
import { LogView } from "./LogView";
import { JsonView } from "./JsonView";
import { ArtifactsTab } from "./ArtifactsTab";
import { StatusBadge } from "./StatusBadge";

type Tab = "driver" | "stdout" | "stderr" | "metadata" | "artifacts";

interface Props {
  run: RunRow | null;
  stdout: string[];
  stderr: string[];
  driver: string[];
}

const TABS: { id: Tab; label: string }[] = [
  { id: "driver", label: "Logs" },
  { id: "stdout", label: "Stdout" },
  { id: "stderr", label: "Stderr" },
  { id: "metadata", label: "Metadata" },
  { id: "artifacts", label: "Artifacts" },
];

export const DetailedView: React.FC<Props> = ({ run, stdout, stderr, driver }) => {
  const [tab, setTab] = useState<Tab>("driver");

  if (!run) {
    return (
      <div className="bg-panel border border-border rounded-md h-full flex items-center justify-center text-mute text-sm">
        select a run to view details
      </div>
    );
  }

  const metadata = {
    run_num: run.run_num,
    run_id: run.run_id,
    pod_id: run.pod_id,
    status: run.status,
    gpu_type: run.gpu_type,
    ip: run.ip,
    ssh_port: run.ssh_port,
    gpus: run.gpus,
    cpu_pct: run.cpu_pct,
    ram_pct: run.ram_pct,
    cost_usd: run.cost_usd,
    cost_per_hr: run.cost_per_hr,
    started_ts: run.started_ts,
    finished_ts: run.finished_ts,
    duration_s: run.duration_s,
  };

  return (
    <div className="bg-panel border border-border rounded-md flex flex-col h-full">
      <div className="px-3 py-2 border-b border-border flex items-center justify-between bg-accentDim/20">
        <div className="text-ink font-medium">
          Detailed View – Run #{run.run_num}
        </div>
        <StatusBadge status={run.status} />
      </div>
      <div className="flex gap-1 px-3 py-2 text-xs border-b border-border">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={clsx(
              "px-2 py-1 rounded font-mono",
              tab === t.id
                ? "text-ink underline decoration-accent underline-offset-4"
                : "text-mute hover:text-ink"
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="flex-1 min-h-0">
        {tab === "stdout" && <LogView lines={stdout} variant="stdout" />}
        {tab === "stderr" && <LogView lines={stderr} variant="stderr" />}
        {tab === "driver" && <LogView lines={driver} variant="driver" />}
        {tab === "metadata" && <JsonView value={metadata} />}
        {tab === "artifacts" && <ArtifactsTab run_num={run.run_num} />}
      </div>
    </div>
  );
};
