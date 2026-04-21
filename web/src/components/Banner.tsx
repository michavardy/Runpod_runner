import React from "react";
import { Skull } from "../icons";
import { shutdownAll } from "../hooks/useEventStream";

export const Banner: React.FC = () => {
  const onShutdown = async () => {
    if (!confirm("Kill all live pods and shut down the orchestrator?")) return;
    try {
      await shutdownAll();
    } catch {
      /* server may have closed the socket before responding */
    }
    setTimeout(() => {
      try {
        window.close();
      } catch {
        /* no-op */
      }
    }, 600);
  };

  return (
    <div className="flex items-center justify-between px-4 py-3">
      <div className="flex items-center gap-3">
        <img
          src="/composer.svg"
          alt="Composer"
          className="w-9 h-9 select-none"
          draggable={false}
        />
        <h1 className="text-ink font-semibold tracking-wide text-lg">
          Runpod Orchestrator
        </h1>
      </div>
      <button
        title="Kill all live pods and shut down"
        onClick={onShutdown}
        className="flex items-center gap-1 px-2 py-1 rounded border border-rose-500/40 text-rose-400 hover:bg-rose-500/10 transition"
      >
        <Skull size={18} />
      </button>
    </div>
  );
};
