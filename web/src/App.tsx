import React, { useMemo, useState } from "react";
import { useEventStream } from "./hooks/useEventStream";
import { Banner } from "./components/Banner";
import { MetadataPanel } from "./components/MetadataPanel";
import { StatusTable } from "./components/StatusTable";
import { DetailedView } from "./components/DetailedView";

export const App: React.FC = () => {
  const state = useEventStream();
  const [selected, setSelected] = useState<number | null>(null);

  const rows = useMemo(
    () => Array.from(state.rows.values()).sort((a, b) => a.run_num - b.run_num),
    [state.rows]
  );

  const selectedRow = selected != null ? state.rows.get(selected) ?? null : rows[0] ?? null;
  const selectedNum = selectedRow?.run_num ?? null;

  const logsBucket =
    selectedNum != null ? state.logs.get(selectedNum) : undefined;
  const stdout = logsBucket?.stdout ?? [];
  const stderr = logsBucket?.stderr ?? [];
  const driver = logsBucket?.driver ?? [];

  return (
    <div className="h-screen w-screen overflow-hidden bg-[#0f1116] flex flex-col">
      <Banner />
      <div className="px-4 pb-4 flex-1 min-h-0 grid grid-cols-[60fr_40fr] gap-4">
        <div className="flex flex-col gap-4 min-w-0 min-h-0">
          <MetadataPanel experiment={state.experiment} />
          <div className="min-w-0 min-h-0 flex-1 overflow-hidden">
            <StatusTable rows={rows} selected={selectedNum} onSelect={setSelected} />
          </div>
        </div>
        <div className="min-w-0 min-h-0">
          <DetailedView run={selectedRow} stdout={stdout} stderr={stderr} driver={driver} />
        </div>
      </div>
    </div>
  );
};
