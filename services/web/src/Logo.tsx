// Sigla: rânduri de text, unul tras cu marker galben.
export function Logo({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect x="5" y="14" width="22" height="7" rx="1" fill="#FFE45C" />
      <path
        d="M7 9h18M7 17.5h18M7 26h12"
        stroke="#1B2A41"
        strokeWidth="2.2"
        strokeLinecap="round"
      />
    </svg>
  )
}
