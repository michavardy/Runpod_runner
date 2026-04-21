import React from "react";

interface Props {
  data: number[];
  height?: number;
  width?: number;
  stroke?: string;
  max?: number; // y-axis upper bound (default 100)
}

export const Sparkline: React.FC<Props> = ({
  data,
  height = 18,
  width = 60,
  stroke = "#10b981",
  max = 100,
}) => {
  if (data.length < 2) {
    return (
      <svg width={width} height={height} className="inline-block align-middle">
        <line x1={0} y1={height - 1} x2={width} y2={height - 1} stroke="#2a2e38" strokeWidth={1} />
      </svg>
    );
  }
  const stepX = width / (data.length - 1);
  const pts = data
    .map((v, i) => {
      const y = height - (Math.max(0, Math.min(v, max)) / max) * (height - 2) - 1;
      return `${(i * stepX).toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return (
    <svg width={width} height={height} className="inline-block align-middle">
      <polyline points={pts} fill="none" stroke={stroke} strokeWidth={1.25} />
    </svg>
  );
};
