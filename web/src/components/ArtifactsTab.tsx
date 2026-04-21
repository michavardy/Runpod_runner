import React, { useEffect, useState } from "react";
import { Download } from "../icons";
import { pickFileIcon } from "../icons";
import { artifactUrl, fetchArtifacts } from "../hooks/useEventStream";

interface Props {
  run_num: number;
}

interface FileItem {
  name: string;
  path: string;
  size: number;
}

export const ArtifactsTab: React.FC<Props> = ({ run_num }) => {
  const [files, setFiles] = useState<FileItem[]>([]);
  const [runDir, setRunDir] = useState<string>("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancel = false;
    setLoading(true);
    const tick = async () => {
      try {
        const { files, run_dir } = await fetchArtifacts(run_num);
        if (!cancel) {
          setFiles(files);
          setRunDir(run_dir);
          setLoading(false);
        }
      } catch {
        if (!cancel) setLoading(false);
      }
    };
    tick();
    const h = window.setInterval(tick, 5000);
    return () => {
      cancel = true;
      window.clearInterval(h);
    };
  }, [run_num]);

  if (loading) return <div className="p-4 text-mute text-sm">loading…</div>;
  return (
    <div className="p-3 space-y-2 overflow-auto log-scroll h-full">
      <div className="text-mute text-xs font-mono truncate" title={runDir}>
        {runDir}
      </div>
      {files.length === 0 && (
        <div className="text-mute text-sm italic">no artifacts yet</div>
      )}
      {files.map((f) => {
        const Icon = pickFileIcon(f.name);
        return (
          <div
            key={f.path}
            className="flex items-center justify-between bg-panelSoft border border-border rounded px-3 py-2"
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-accent">
                <Icon size={20} />
              </span>
              <div className="min-w-0">
                <div className="text-ink text-sm truncate">{f.name}</div>
                <div className="text-mute text-[11px]">
                  {humanSize(f.size)} · {f.path}
                </div>
              </div>
            </div>
            <a
              href={artifactUrl(run_num, f.path)}
              className="p-1.5 rounded border border-border hover:bg-white/5 text-accent"
              title="Download"
            >
              <Download size={16} />
            </a>
          </div>
        );
      })}
    </div>
  );
};

function humanSize(n: number): string {
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i++;
  }
  return `${n.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}
