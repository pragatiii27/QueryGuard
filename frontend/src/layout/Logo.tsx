/** A shield made of three result rows, the last one stopped short. */
export function Logo({ compact }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5 font-semibold">
      <svg width="24" height="26" viewBox="0 0 24 26" aria-hidden>
        <path d="M1 2h22v11c0 6-5 10-11 12C6 23 1 19 1 13Z" fill="var(--brand)" />
        <path d="M6 8h12M6 12.5h12M8.5 17h4" stroke="var(--brand-ink)" strokeWidth="2" />
      </svg>
      <span className={compact ? "lg:hidden" : ""}>QueryGuard AI</span>
    </span>
  );
}
