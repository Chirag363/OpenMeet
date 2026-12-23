"use client";

import { MonitorSmartphone } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type SignIn } from "@/lib/api";

/** Every browser and app that is signed in. Ending one takes effect at once. */
export function SignIns() {
  const { busy, perform, report } = useConsole();
  const [items, setItems] = useState<SignIn[]>([]);

  const load = useCallback(async () => setItems(await api<SignIn[]>("signins")), []);
  useEffect(() => {
    load().catch(report);
  }, [load, report]);

  const end = (item: SignIn) =>
    void perform("signin", async () => {
      await api(`signins/${item.id}`, "DELETE");
      await load();
      toast.success(`Signed out ${item.device}`);
    });

  return (
    <section className="rounded-2xl border border-line bg-card p-6">
      <div className="flex items-center gap-2.5">
        <span className="inline-flex size-9 items-center justify-center rounded-xl border border-line-strong bg-fill text-ink-2">
          <MonitorSmartphone className="size-4" aria-hidden="true" />
        </span>
        <div>
          <h2 className="font-display text-base font-semibold text-foreground">Signed-in devices</h2>
          <p className="text-xs text-ink-4">Changing the operator token signs everyone out</p>
        </div>
      </div>
      <ul className="mt-4 flex flex-col divide-y divide-line">
        {items.map((item) => (
          <li key={item.id} className="flex items-center justify-between gap-3 py-2.5">
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-foreground">{item.device}</p>
              <p className="text-[11px] text-ink-4">
                Since {new Date(item.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
              </p>
            </div>
            {item.current ? (
              <span className="text-xs text-ink-3">This device</span>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!!busy}
                aria-label={`Sign out ${item.device}`}
                onClick={() => end(item)}
                className="border-line-strong bg-surface-sunken text-xs"
              >
                Sign out
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
