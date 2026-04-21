import React from "react";
import type { ExperimentState } from "../types";
import clsx from "clsx";

interface Props {
  experiment: ExperimentState;
}

function costTone(remaining: number | null): string {
  if (remaining == null) return "text-mute";
  if (remaining < 0.5) return "text-rose-400";
  if (remaining < 2) return "text-amber-400";
  return "text-emerald-400";
}

export const MetadataPanel: React.FC<Props> = ({ experiment }) => {
  const pctDone =
    experiment.total_runs > 0
      ? Math.min(1, experiment.finished / experiment.total_runs)
      : 0;
  const remaining =
    experiment.account_balance_usd != null
      ? experiment.account_balance_usd - experiment.total_cost_usd
      : null;

  return (
    <div className="bg-panel border border-border rounded-md p-3">
      <div className="flex items-center justify-between mb-2">
        <div className="text-ink font-medium">Global Job Metadata</div>
        <a
          href={experiment.console_url}
          target="_blank"
          rel="noreferrer"
          className="text-xs text-cyan-400 hover:text-cyan-300 underline decoration-dotted"
          title="Open RunPod console"
        >
          RunPod Console ↗
        </a>
      </div>

      <div className="grid grid-cols-[120px_1fr] gap-y-1 text-sm">
        <div className="text-mute">Experiment Name:</div>
        <div className="text-ink">{experiment.experiment_id ?? "—"}</div>

        <div className="text-mute">Total Runs:</div>
        <div className="flex items-center gap-2">
          <span className="text-ink">
            {experiment.finished} / {experiment.total_runs}
          </span>
          <span className="text-mute text-xs">(active capacity)</span>
        </div>
        <div />
        <div className="w-full h-[6px] rounded bg-[#2a2e38] overflow-hidden mb-1">
          <div
            className="h-full bg-gradient-to-r from-rose-500 via-fuchsia-500 to-cyan-400"
            style={{ width: `${pctDone * 100}%` }}
          />
        </div>

        <div className="text-mute">Project Cost:</div>
        <div className="flex items-center gap-2">
          <span className={clsx("font-semibold", costTone(remaining))}>
            ${experiment.total_cost_usd.toFixed(2)}
            {experiment.account_balance_usd != null
              ? ` / $${experiment.account_balance_usd.toFixed(2)}`
              : ""}
          </span>
        </div>

        <div className="text-mute">Job Image:</div>
        <div className="text-ink font-mono text-xs truncate">{experiment.image ?? "—"}</div>
      </div>
    </div>
  );
};
