import type { ReactNode } from "react";

/**
 * A long explanation, closed until asked for. Native <details>, so it works from
 * the keyboard, needs no client code, and keeps the text in the page for search
 * and screen readers. For explanations only: errors, warnings and live figures
 * stay on screen.
 */
export default function Explain({ children, label = "Explain" }: { children: ReactNode; label?: string }) {
  return (
    <details className="my-1 min-w-0 text-xs">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-muted hover:text-accent [&::-webkit-details-marker]:hidden">
        <span aria-hidden="true" className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-full border border-current text-[9px] leading-none">i</span>
        {label}
      </summary>
      <div className="mt-1">{children}</div>
    </details>
  );
}
