import React, { useEffect, useRef } from "react";
import clsx from "clsx";

interface Props {
  lines: string[];
  variant?: "stdout" | "stderr" | "driver";
  autoTail?: boolean;
}

// Stateless syntax highlighter: rule-based tokenization per line.
function highlight(line: string, variant: Props["variant"]) {
  // Collapse ANSI escape codes
  line = line.replace(/\x1b\[[0-9;]*m/g, "");

  const tokens: React.ReactNode[] = [];
  let rest = line;

  const emit = (text: string, cls?: string) => {
    if (!text) return;
    tokens.push(
      cls ? (
        <span key={tokens.length} className={cls}>
          {text}
        </span>
      ) : (
        <React.Fragment key={tokens.length}>{text}</React.Fragment>
      )
    );
  };

  // Leading [timestamp]
  const tsMatch = rest.match(/^(\[\d{1,2}:\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\])\s*/);
  if (tsMatch) {
    emit(tsMatch[1], "text-slate-500");
    emit(" ");
    rest = rest.slice(tsMatch[0].length);
  }

  // Level
  const levelMatch = rest.match(/^(DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL)\b/);
  if (levelMatch) {
    const cls =
      levelMatch[1] === "ERROR" || levelMatch[1] === "CRITICAL"
        ? "text-rose-400 font-semibold"
        : levelMatch[1].startsWith("WARN")
        ? "text-amber-400 font-semibold"
        : "text-cyan-400";
    emit(levelMatch[1], cls);
    rest = rest.slice(levelMatch[0].length);
  }

  // Python traceback anchor
  if (rest.startsWith("Traceback (most recent call last):")) {
    emit(rest, "text-rose-300");
    return tokens;
  }

  // File "..." line N
  const fileMatch = rest.match(/^(\s*File ")([^"]+)(", line )(\d+)(.*)$/);
  if (fileMatch) {
    emit(fileMatch[1], "text-mute");
    emit(fileMatch[2], "text-cyan-300");
    emit(fileMatch[3], "text-mute");
    emit(fileMatch[4], "text-amber-300");
    emit(fileMatch[5]);
    return tokens;
  }

  // Exception: message
  const excMatch = rest.match(/^([A-Z][A-Za-z_.]+Error|Exception)(: .*)$/);
  if (excMatch) {
    emit(excMatch[1], "text-rose-400 font-semibold");
    emit(excMatch[2], "text-rose-300");
    return tokens;
  }

  // URLs
  const urlRe = /(https?:\/\/[^\s]+)/g;
  let lastIdx = 0;
  let m: RegExpExecArray | null;
  const urlTokens: { start: number; end: number; url: string }[] = [];
  while ((m = urlRe.exec(rest))) {
    urlTokens.push({ start: m.index, end: m.index + m[0].length, url: m[0] });
  }
  if (urlTokens.length > 0) {
    for (const u of urlTokens) {
      emit(rest.slice(lastIdx, u.start));
      tokens.push(
        <a
          key={tokens.length}
          href={u.url}
          target="_blank"
          rel="noreferrer"
          className="text-cyan-400 underline decoration-dotted hover:text-cyan-300"
        >
          {u.url}
        </a>
      );
      lastIdx = u.end;
    }
    emit(rest.slice(lastIdx));
    return tokens;
  }

  // Fallback: plain, with stderr tint
  emit(rest, variant === "stderr" ? "text-rose-200" : undefined);
  return tokens;
}

export const LogView: React.FC<Props> = ({ lines, variant = "stdout", autoTail = true }) => {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!autoTail) return;
    const el = ref.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [lines, autoTail]);

  // Collapse consecutive tqdm progress-bar lines to the latest.
  const cleaned: string[] = [];
  for (const line of lines) {
    const isTqdm = /\d{1,3}%\|.*\|/.test(line);
    if (isTqdm && cleaned.length && /\d{1,3}%\|.*\|/.test(cleaned[cleaned.length - 1])) {
      cleaned[cleaned.length - 1] = line;
    } else {
      cleaned.push(line);
    }
  }

  return (
    <div
      ref={ref}
      className={clsx(
        "log-scroll font-mono text-[12.5px] leading-[1.45] overflow-auto px-3 py-2 whitespace-pre-wrap break-words",
        variant === "stderr" ? "bg-rose-950/20" : "bg-black/30",
        "h-full"
      )}
    >
      {cleaned.length === 0 && (
        <div className="text-mute italic">waiting for output…</div>
      )}
      {cleaned.map((line, i) => (
        <div key={i} className="text-ink">
          {highlight(line, variant)}
        </div>
      ))}
    </div>
  );
};
