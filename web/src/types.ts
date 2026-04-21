// Shared TS types mirroring the Python RunEvent subclasses.

export type EventKind =
  | "ExperimentMeta"
  | "StatusChange"
  | "PodCreated"
  | "LogLine"
  | "Metrics"
  | "Finished";

export interface BaseEvent {
  kind: EventKind;
  run_num: number;
  run_id: string;
  ts: number;
}

export interface ExperimentMetaEvent extends BaseEvent {
  kind: "ExperimentMeta";
  experiment_id: string;
  image: string;
  total_runs: number;
  account_balance_usd: number | null;
  console_url: string;
}

export interface StatusChangeEvent extends BaseEvent {
  kind: "StatusChange";
  status: string;
}

export interface PodCreatedEvent extends BaseEvent {
  kind: "PodCreated";
  pod_id: string;
  gpu_type: string;
  ip: string | null;
  ssh_port: number | null;
}

export interface LogLineEvent extends BaseEvent {
  kind: "LogLine";
  source: "driver" | "stdout" | "stderr" | "system";
  level: string;
  text: string;
}

export interface GpuSample {
  name: string;
  util_pct: number;
  mem_pct: number;
}

export interface MetricsEvent extends BaseEvent {
  kind: "Metrics";
  cpu_pct: number;
  gpus: GpuSample[];
  ram_pct: number;
  cost_usd: number;
  cost_per_hr: number;
}

export interface FinishedEvent extends BaseEvent {
  kind: "Finished";
  exit_code: number;
  status: string;
  error: string | null;
  duration_s: number;
  total_cost_usd: number;
}

export type RunEvent =
  | ExperimentMetaEvent
  | StatusChangeEvent
  | PodCreatedEvent
  | LogLineEvent
  | MetricsEvent
  | FinishedEvent;

// ---- Derived UI state ------------------------------------------------------

export interface RunRow {
  run_num: number;
  run_id: string;
  pod_id: string | null;
  status: string;
  gpu_type: string;
  ip: string | null;
  ssh_port: number | null;
  // latest metric sample
  cpu_pct: number;
  ram_pct: number;
  gpus: GpuSample[];
  cost_usd: number;
  cost_per_hr: number;
  // ring buffers for sparklines
  cpu_history: number[];
  ram_history: number[];
  gpu_history: number[][]; // per-device util history
  cost_history: number[];
  // timing
  started_ts: number | null;
  finished_ts: number | null;
  duration_s: number;
}

export interface ExperimentState {
  experiment_id: string | null;
  image: string | null;
  total_runs: number;
  account_balance_usd: number | null;
  total_cost_usd: number;
  finished: number;
  console_url: string;
}
