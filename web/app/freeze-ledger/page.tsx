"use client";
import FreezeLedgerView from '@/components/FreezeLedgerView';
import AllCityNoPanel from '@/components/AllCityNoPanel';

// FreezeLedger: the private daily paper YES/NO ledger (docs/FREEZE_LEDGER.md). Read-only; follows the sign-in switch (open with sign-in off).
export default function FreezeLedgerPage(){
 return <main className="mx-auto max-w-6xl space-y-4 p-4">
  <h1 className="text-lg font-semibold">FreezeLedger</h1>
  <FreezeLedgerView/>
  <AllCityNoPanel/>
 </main>;
}
