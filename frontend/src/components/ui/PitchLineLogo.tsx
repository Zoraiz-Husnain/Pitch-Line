interface Props {
  size?: number;
  monochrome?: boolean;
}

export function PitchLineLogo({ size = 28, monochrome = false }: Props) {
  const accent = monochrome ? "var(--ink)" : "var(--green)";
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <rect
        x="2"
        y="4"
        width="28"
        height="24"
        rx="4"
        stroke={accent}
        strokeWidth="1.75"
        fill="var(--surface-raised)"
      />
      <line x1="16" y1="4" x2="16" y2="28" stroke={accent} strokeWidth="1.5" />
      <circle cx="16" cy="16" r="4.25" stroke={accent} strokeWidth="1.5" />
      <path
        d="M7 22C11.5 18.5 14.5 13.5 23.5 10.5"
        stroke="var(--ink)"
        strokeWidth="1.6"
        strokeDasharray="2.5 2"
      />
      <circle cx="23.5" cy="10.5" r="2.25" fill={accent} />
    </svg>
  );
}
