import { useEffect, useReducer, useRef } from "react";
import type { ExperimentState, RunEvent, RunRow } from "../types";

interface State {
  rows: Map<number, RunRow>;
  experiment: ExperimentState;
  logs: Map<number, { stdout: string[]; stderr: string[]; driver: string[] }>;
}

function initial(): State {
  return {
    rows: new Map(),
    experiment: {
      experiment_id: null,
      image: null,
      total_runs: 0,
      account_balance_usd: null,
      total_cost_usd: 0,
      finished: 0,
      console_url: "https://www.runpod.io/console/pods",
    },
    logs: new Map(),
  };
}

function ensureRow(rows: Map<number, RunRow>, run_num: number, run_id: string): RunRow {
  const existing = rows.get(run_num);
  if (existing) return existing;
  const r: RunRow = {
    run_num,
    run_id,
    pod_id: null,
    status: "pending",
    gpu_type: "",
    ip: null,
    ssh_port: null,
    cpu_pct: 0,
    ram_pct: 0,
    gpus: [],
    cost_usd: 0,
    cost_per_hr: 0,
    cpu_history: [],
    ram_history: [],
    gpu_history: [],
    cost_history: [],
    started_ts: null,
    finished_ts: null,
    duration_s: 0,
  };
  rows.set(run_num, r);
  return r;
}

function ensureLog(logs: State["logs"], n: number) {
  let l = logs.get(n);
  if (!l) {
    l = { stdout: [], stderr: [], driver: [] };
    logs.set(n, l);
  }
  return l;
}

function pushBounded(arr: number[], v: number, max = 60): number[] {
  const next = arr.length >= max ? arr.slice(arr.length - max + 1) : arr.slice();
  next.push(v);
  return next;
}

function reducer(state: State, evt: RunEvent): State {
  const rows = new Map(state.rows);
  const logs = new Map(state.logs);
  const experiment = { ...state.experiment };

  if (evt.kind === "ExperimentMeta") {
    experiment.experiment_id = evt.experiment_id;
    experiment.image = evt.image;
    experiment.total_runs = evt.total_runs;
    experiment.account_balance_usd = evt.account_balance_usd;
    experiment.console_url = evt.console_url;
    return { rows, experiment, logs };
  }

  if (evt.run_num <= 0) return state;

  const row = { ...ensureRow(rows, evt.run_num, evt.run_id) };

  switch (evt.kind) {
    case "StatusChange":
      row.status = evt.status;
      if (evt.status === "running" && row.started_ts == null) row.started_ts = evt.ts;
      break;
    case "PodCreated":
      row.pod_id = evt.pod_id;
      row.gpu_type = evt.gpu_type;
      row.ip = evt.ip;
      row.ssh_port = evt.ssh_port;
      break;
    case "Metrics": {
      row.cpu_pct = evt.cpu_pct;
      row.ram_pct = evt.ram_pct;
      row.gpus = evt.gpus;
      row.cost_usd = evt.cost_usd;
      row.cost_per_hr = evt.cost_per_hr;
      row.cpu_history = pushBounded(row.cpu_history, evt.cpu_pct);
      row.ram_history = pushBounded(row.ram_history, evt.ram_pct);
      row.cost_history = pushBounded(row.cost_history, evt.cost_usd);
      const gpuH = evt.gpus.map((g, i) =>
        pushBounded(row.gpu_history[i] ?? [], g.util_pct)
      );
      row.gpu_history = gpuH;
      break;
    }
    case "Finished":
      row.status = evt.status;
      row.finished_ts = evt.ts;
      row.duration_s = evt.duration_s;
      row.cost_usd = evt.total_cost_usd;
      experiment.total_cost_usd += evt.total_cost_usd;
      experiment.finished += 1;
      break;
    case "LogLine": {
      const bucket = ensureLog(logs, evt.run_num);
      const line = `[${new Date(evt.ts * 1000).toLocaleTimeString()}] ${evt.text}`;
      const append = (arr: string[]) => {
        const next = arr.length >= 5000 ? arr.slice(1) : arr.slice();
        next.push(line);
        return next;
      };
      if (evt.source === "stdout") bucket.stdout = append(bucket.stdout);
      else if (evt.source === "stderr") bucket.stderr = append(bucket.stderr);
      else bucket.driver = append(bucket.driver);
      logs.set(evt.run_num, bucket);
      break;
    }
  }
  rows.set(evt.run_num, row);
  return { rows, experiment, logs };
}

function getToken(): string {
  return new URLSearchParams(window.location.search).get("token") ?? "";
}

export function useEventStream() {
  const [state, dispatch] = useReducer(reducer, undefined, initial);
  const ws = useRef<WebSocket | null>(null);

  useEffect(() => {
    const token = getToken();
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${window.location.host}/ws?token=${token}`;
    const sock = new WebSocket(url);
    ws.current = sock;

    sock.onmessage = (e) => {
      try {
        const evt = JSON.parse(e.data) as RunEvent;
        dispatch(evt);
      } catch (err) {
        console.warn("bad event", err);
      }
    };
    sock.onerror = (e) => console.warn("ws error", e);

    return () => sock.close();
  }, []);

  return state;
}

export async function killRun(run_num: number): Promise<void> {
  const token = getToken();
  await fetch(`/api/run/${run_num}/kill?token=${token}`, { method: "POST" });
}

export async function killAll(): Promise<void> {
  const token = getToken();
  await fetch(`/api/kill-all?token=${token}`, { method: "POST" });
}

export async function shutdownAll(): Promise<void> {
  const token = getToken();
  await fetch(`/api/shutdown?token=${token}`, { method: "POST" });
}

export async function fetchStdout(run_num: number): Promise<string> {
  const token = getToken();
  const r = await fetch(`/api/runs/${run_num}/stdout?token=${token}`);
  return (await r.json()).text || "";
}

export async function fetchStderr(run_num: number): Promise<string> {
  const token = getToken();
  const r = await fetch(`/api/runs/${run_num}/stderr?token=${token}`);
  return (await r.json()).text || "";
}

export async function fetchArtifacts(
  run_num: number
): Promise<{ files: { name: string; path: string; size: number }[]; run_dir: string }> {
  const token = getToken();
  const r = await fetch(`/api/runs/${run_num}/artifacts?token=${token}`);
  return await r.json();
}

export function artifactUrl(run_num: number, rel: string): string {
  const token = getToken();
  return `/api/runs/${run_num}/artifacts/${encodeURIComponent(rel)}?token=${token}`;
}
