export function Logo({ size = 34 }: { size?: number }) {
  // own simple mark: roofline over a stamp block
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 34 34" aria-hidden="true">
      <rect x="1" y="1" width="32" height="32" rx="7" fill="#e8632b" />
      <path d="M6 15 L17 7 L28 15" stroke="#fff" strokeWidth="2.6" fill="none" strokeLinejoin="round" />
      <rect x="9" y="16" width="16" height="11" rx="1.5" fill="#fff" />
      <path d="M12 27v-5a5 5 0 0 1 10 0v5" fill="#e8632b" />
    </svg>
  )
}
