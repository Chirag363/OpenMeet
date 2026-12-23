"use client";

import { Loader2, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useConsole } from "@/features/console/ConsoleProvider";
import { api, type ServerTool, type ToolServer } from "@/lib/api";

// The two safety questions, as the choices that make sense together.
const RATINGS = [
  { value: "off private_only", label: "Off" },
  { value: "read_only private_only", label: "Only reads, ask me before saying it" },
  { value: "read_only call_shareable", label: "Only reads, anyone may hear it" },
  { value: "sensitive_write private_only", label: "Changes something, ask me first" },
];
const rating = (tool: ServerTool) =>
  tool.effect === "read_only" ? `read_only ${tool.visibility}` : `${tool.effect} private_only`;

const field = "h-9 border-line-strong bg-surface-sunken text-sm font-normal text-foreground";

/** The operator's own MCP servers, with a decision about every tool. */
export function ToolServers() {
  const { busy, perform, report } = useConsole();
  const [servers, setServers] = useState<ToolServer[]>([]);

  const load = useCallback(async () => setServers(await api<ToolServer[]>("tool-servers")), []);
  useEffect(() => {
    load().catch(report);
  }, [load, report]);

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    void perform("server", async () => {
      await api("tool-servers", "POST", Object.fromEntries(new FormData(form)));
      form.reset();
      await load();
      toast.success("Connected. Choose what each tool may do");
    });
  }

  const act = (name: string, path: string, method: string, done: string, data?: unknown) =>
    void perform(name, async () => {
      await api(`tool-servers/${path}`, method, data);
      await load();
      toast.success(done);
    });

  return (
    <>
      <p className="text-sm leading-relaxed text-ink-3">
        Connect any MCP server over HTTPS. Every tool starts off, and you decide what each one may do. Servers on a
        private network need to be listed in <code className="font-mono text-xs">OPENMEET_TOOL_HOSTS</code>.
      </p>
      {servers.map((server) => (
        <div key={server.id} className="rounded-xl border border-line">
          <div className="flex items-center gap-2 px-3.5 py-2">
            <div className="mr-auto min-w-0">
              <h3 className="truncate text-sm font-medium text-foreground">{server.name}</h3>
              <p className="truncate font-mono text-[11px] text-ink-4">{server.address}</p>
            </div>
            <Button
              type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Read the tools of ${server.name} again`}
              onClick={() => act(`refresh ${server.id}`, `${server.id}/refresh`, "POST", "Tools are up to date")}
            >
              <RefreshCw className={busy === `refresh ${server.id}` ? "size-3.5 animate-spin" : "size-3.5"} />
            </Button>
            <Button
              type="button" variant="ghost" size="icon-sm" disabled={!!busy} aria-label={`Remove ${server.name}`}
              onClick={() => act("remove", server.id, "DELETE", `Removed ${server.name}`)}
            >
              <Trash2 className="size-3.5" />
            </Button>
          </div>
          <ul className="obsidian-scroll max-h-96 divide-y divide-line overflow-y-auto border-t border-line">
            {server.tools.map((tool) => (
              <li key={tool.name} className="flex flex-col gap-2 px-3.5 py-3">
                <div>
                  <p className="font-mono text-xs break-all text-foreground">{tool.name}</p>
                  <p className="mt-0.5 line-clamp-2 text-xs leading-relaxed text-ink-3">{tool.description}</p>
                </div>
                <Select
                  value={rating(tool)}
                  disabled={!!busy}
                  onValueChange={(value) => {
                    const [effect, visibility] = value.split(" ");
                    act("rate", `${server.id}/tools`, "PUT", `Updated ${tool.name}`, { tool: tool.name, effect, visibility });
                  }}
                >
                  <SelectTrigger aria-label={`What ${tool.name} may do`} className={`w-full ${field}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="border-line-strong bg-popover text-foreground">
                    <SelectGroup>
                      {RATINGS.map((option) => (
                        <SelectItem key={option.value} value={option.value}>
                          {option.label}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
                {tool.effect === "off" && (
                  <p className="text-[11px] text-ink-4">
                    {tool.says_read_only ? "The server says this only reads." : "The server does not say this only reads."}{" "}
                    Check for yourself.
                  </p>
                )}
              </li>
            ))}
            {server.tools.length === 0 && <li className="px-3.5 py-3 text-xs text-ink-3">This server has no tools.</li>}
          </ul>
        </div>
      ))}
      <form onSubmit={add} className="flex flex-col gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
            Name
            <Input name="name" required maxLength={40} pattern="\w[\w \-]*" placeholder="Runbooks" className={field} />
          </label>
          <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
            Token (optional)
            <Input name="token" type="password" autoComplete="off" maxLength={2000} className={field} />
          </label>
        </div>
        <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
          Address
          <Input name="url" type="url" required maxLength={500} placeholder="https://example.com/mcp" className={field} />
        </label>
        <Button type="submit" size="sm" disabled={!!busy} className="self-start">
          {busy === "server" && <Loader2 className="animate-spin" />}
          Connect server
        </Button>
      </form>
    </>
  );
}
