"use client";

import { usePathname } from "next/navigation";

// The global bar and the signals rail belong to the paused trading screens.
// They are left out of the two live sections, which also stops their polling.
export default function OnDemandChrome({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (pathname?.startsWith("/freeze-ledger") || pathname?.startsWith("/predictive")) return null;
  return <>{children}</>;
}
