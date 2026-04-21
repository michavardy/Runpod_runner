// Hand-rolled inline-SVG icon set.
import React from "react";

type IconProps = React.SVGProps<SVGSVGElement> & { size?: number };

const base = (size = 16) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.75,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
});

export const Cloud = ({ size = 16, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M17.5 19a5.5 5.5 0 0 0 .55-10.97 7 7 0 0 0-13.48 2.02A4.5 4.5 0 0 0 5.5 19h12z" />
  </svg>
);

export const Bolt = ({ size = 16, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z" />
  </svg>
);

export const Skull = ({ size = 18, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M12 3c-4.97 0-9 3.8-9 8.5 0 2.6 1.3 4.9 3.4 6.4V21h3v-2h5v2h3v-3.1c2.1-1.5 3.4-3.8 3.4-6.4C21 6.8 16.97 3 12 3z" />
    <circle cx="9" cy="12" r="1.5" />
    <circle cx="15" cy="12" r="1.5" />
    <path d="M10.5 17l1.5-2 1.5 2" />
  </svg>
);

export const Play = ({ size = 14, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M7 4v16l13-8L7 4z" />
  </svg>
);

export const Stop = ({ size = 14, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <rect x="6" y="6" width="12" height="12" rx="1.5" />
  </svg>
);

export const Kill = ({ size = 14, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M6 6l12 12M18 6L6 18" />
  </svg>
);

export const Escalate = ({ size = 14, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M12 19V5M6 11l6-6 6 6" />
  </svg>
);

export const Eye = ({ size = 14, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
);

export const Download = ({ size = 14, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M12 3v12M6 11l6 6 6-6M5 21h14" />
  </svg>
);

export const FilePkl = ({ size = 18, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M6 3h8l4 4v14H6z" />
    <path d="M14 3v4h4" />
    <text x="12" y="17" textAnchor="middle" fontSize="5" stroke="none" fill="currentColor" fontFamily="monospace">
      .pkl
    </text>
  </svg>
);

export const FileTxt = ({ size = 18, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M6 3h8l4 4v14H6z" />
    <path d="M14 3v4h4" />
    <path d="M9 12h6M9 16h6" />
  </svg>
);

export const FileJson = ({ size = 18, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M6 3h8l4 4v14H6z" />
    <path d="M14 3v4h4" />
    <text x="12" y="17" textAnchor="middle" fontSize="5" stroke="none" fill="currentColor" fontFamily="monospace">
      {"{}"}
    </text>
  </svg>
);

export const FileH5 = ({ size = 18, ...rest }: IconProps) => (
  <svg {...base(size)} {...rest}>
    <path d="M6 3h8l4 4v14H6z" />
    <path d="M14 3v4h4" />
    <text x="12" y="17" textAnchor="middle" fontSize="5" stroke="none" fill="currentColor" fontFamily="monospace">
      .h5
    </text>
  </svg>
);

export function pickFileIcon(name: string): React.FC<IconProps> {
  const ext = name.toLowerCase().split(".").pop() || "";
  if (ext === "pkl" || ext === "pt" || ext === "ckpt") return FilePkl;
  if (ext === "json") return FileJson;
  if (ext === "h5" || ext === "hdf5" || ext === "safetensors") return FileH5;
  return FileTxt;
}
