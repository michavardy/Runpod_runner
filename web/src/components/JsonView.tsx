import React, { useState } from "react";
import clsx from "clsx";

interface Props {
  value: unknown;
}

const keyCls = "text-cyan-300";
const strCls = "text-emerald-300";
const numCls = "text-amber-300";
const boolCls = "text-fuchsia-300";
const nullCls = "text-rose-300";
const punctCls = "text-mute";

function ValueNode({ value, depth }: { value: unknown; depth: number }): React.ReactElement {
  if (value === null) return <span className={nullCls}>null</span>;
  if (typeof value === "boolean") return <span className={boolCls}>{String(value)}</span>;
  if (typeof value === "number") return <span className={numCls}>{value}</span>;
  if (typeof value === "string") return <span className={strCls}>"{value}"</span>;
  if (Array.isArray(value)) return <ArrayNode arr={value} depth={depth} />;
  if (typeof value === "object") return <ObjectNode obj={value as Record<string, unknown>} depth={depth} />;
  return <span>{String(value)}</span>;
}

function ArrayNode({ arr, depth }: { arr: unknown[]; depth: number }) {
  const [open, setOpen] = useState(depth < 2);
  if (arr.length === 0) return <span className={punctCls}>[]</span>;
  return (
    <span>
      <button
        className={clsx("cursor-pointer select-none", punctCls)}
        onClick={() => setOpen((o) => !o)}
      >
        [{open ? "" : ` … ${arr.length} items `}
      </button>
      {open && (
        <div className="pl-4 border-l border-border/50 ml-1">
          {arr.map((v, i) => (
            <div key={i}>
              <ValueNode value={v} depth={depth + 1} />
              {i < arr.length - 1 && <span className={punctCls}>,</span>}
            </div>
          ))}
        </div>
      )}
      <span className={punctCls}>]</span>
    </span>
  );
}

function ObjectNode({ obj, depth }: { obj: Record<string, unknown>; depth: number }) {
  const entries = Object.entries(obj);
  const [open, setOpen] = useState(depth < 2);
  if (entries.length === 0) return <span className={punctCls}>{"{}"}</span>;
  return (
    <span>
      <button
        className={clsx("cursor-pointer select-none", punctCls)}
        onClick={() => setOpen((o) => !o)}
      >
        {"{"}
        {!open && ` … ${entries.length} keys `}
      </button>
      {open && (
        <div className="pl-4 border-l border-border/50 ml-1">
          {entries.map(([k, v], i) => (
            <div key={k}>
              <span className={keyCls}>"{k}"</span>
              <span className={punctCls}>: </span>
              <ValueNode value={v} depth={depth + 1} />
              {i < entries.length - 1 && <span className={punctCls}>,</span>}
            </div>
          ))}
        </div>
      )}
      <span className={punctCls}>{"}"}</span>
    </span>
  );
}

export const JsonView: React.FC<Props> = ({ value }) => (
  <div className="font-mono text-[12.5px] leading-[1.5] px-3 py-2 h-full overflow-auto log-scroll">
    <ValueNode value={value} depth={0} />
  </div>
);
