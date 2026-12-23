"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

const TABS = [
  { href: "/", label: "Overview" },
  { href: "/board", label: "Board" },
  { href: "/opportunities", label: "Opportunities" },
  { href: "/paper-trades", label: "Paper Trades" },
  { href: "/freeze-ledger", label: "FreezeLedger" },
  { href: "/predictive", label: "Predictive" },
  { href: "/strategies", label: "Strategies" },
  { href: "/clusters", label: "City Clusters" },
  { href: "/globe", label: "Globe" },
  { href: "/live", label: "Live Weather" },
  { href: "/monitor", label: "City Monitor" },
  { href: "/analytics", label: "Analytics" },
  { href: "/databank", label: "Data Bank" },
  { href: "/synthesis", label: "Synthesis" },
  { href: "/backtest", label: "Backtest" },
  { href: "/campaigns", label: "Campaigns" },
  { href: "/goals", label: "Goals" },
  { href: "/workflows", label: "Workflows" },
  { href: "/docs", label: "How it works" },
];

// The two sections kept live (Hassan, 23 Dec). Everything else opens on demand.
const LIVE = ["/freeze-ledger", "/predictive"];

export default function NavTabs() {
  const pathname = usePathname();
  const [more, setMore] = useState(false);
  const isActive = (href: string) => (href === "/" ? pathname === "/" : !!pathname?.startsWith(href));
  const shown = TABS.filter((tab) => more || LIVE.includes(tab.href) || isActive(tab.href));
  return (
    <nav className="flex gap-1 overflow-x-auto border-b border-border bg-panel2 px-2 text-sm">
      {shown.map((tab) => {
        const active = isActive(tab.href);
        return (
          <Link
            key={tab.href}
            href={tab.href}
            className={`whitespace-nowrap px-3 py-2 border-b-2 ${
              active ? "border-accent text-accent" : "border-transparent text-muted hover:text-text"
            }`}
          >
            {tab.label}
          </Link>
        );
      })}
      <button type="button" aria-expanded={more} onClick={() => setMore((v) => !v)}
        className="ml-auto whitespace-nowrap px-3 py-2 text-muted hover:text-text">
        {more ? "Less" : "More"}
      </button>
    </nav>
  );
}
