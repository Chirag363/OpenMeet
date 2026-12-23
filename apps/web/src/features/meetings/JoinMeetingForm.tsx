"use client";

import { FormEvent, useState } from "react";
import { Loader2, Radio, Settings2, Video } from "lucide-react";
import SpotlightCard from "@/components/SpotlightCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { KnowledgeBase } from "@/lib/api";

function detectPlatform(url: string): "google_meet" | "zoom" | null {
  try {
    const parsed = new URL(url.trim());
    if (parsed.protocol !== "https:") return null;
    if (parsed.hostname === "meet.google.com") return "google_meet";
    if (parsed.hostname === "zoom.us" || parsed.hostname.endsWith(".zoom.us")) return "zoom";
    return null;
  } catch {
    return null;
  }
}

export function JoinMeetingForm({
  bases,
  knowledgeAvailable,
  indexing,
  recallConfigured,
  busy,
  active,
  onJoin,
  onOpenSettings,
}: {
  bases: KnowledgeBase[];
  knowledgeAvailable: boolean;
  indexing: boolean;
  recallConfigured: boolean;
  busy: string;
  active: boolean;
  onJoin: (event: FormEvent<HTMLFormElement>) => void;
  onOpenSettings: () => void;
}) {
  const [meetingUrl, setMeetingUrl] = useState("");
  const [knowledgeId, setKnowledgeId] = useState("none");
  const detected = detectPlatform(meetingUrl);
  const eligibleBases = bases.filter((item) => item.allow_spoken_answers && item.ready_count > 0);

  return (
    <SpotlightCard
      spotlightColor="var(--primary)"
      intensity={0.11}
      borderGlow={0.45}
      className="rounded-2xl p-5"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="inline-flex size-8 items-center justify-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
            <Video className="size-4" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-display text-base font-semibold text-foreground">
              Join a meeting
            </h2>
            <p className="text-[11px] text-ink-4">Google Meet or Zoom HTTPS link</p>
          </div>
        </div>
        {detected && (
          <Badge
            variant="outline"
            className="border-primary/35 bg-primary/10 font-mono text-[10px] text-primary"
          >
            {detected === "google_meet" ? "Google Meet" : "Zoom"}
          </Badge>
        )}
      </div>

      <form
        onSubmit={(event) => {
          onJoin(event);
          setMeetingUrl("");
          setKnowledgeId("none");
        }}
        className="mt-5 flex flex-col gap-4"
      >
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="meeting-url" className="text-xs font-medium text-ink-2">
            Meeting link
          </Label>
          <Input
            id="meeting-url"
            name="meeting_url"
            type="url"
            value={meetingUrl}
            onChange={(event) => setMeetingUrl(event.target.value)}
            placeholder="https://meet.google.com/abc-defg-hij"
            required
            className="h-10 border-line-strong bg-surface-sunken font-mono text-xs placeholder:font-sans placeholder:text-ink-5"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="bot-name" className="text-xs font-medium text-ink-2">
            Bot display name
          </Label>
          <Input
            id="bot-name"
            name="bot_name"
            defaultValue="OpenMeet"
            maxLength={60}
            required
            className="h-10 border-line-strong bg-surface-sunken text-sm"
          />
        </div>

        {knowledgeAvailable && (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="knowledge-context" className="text-xs font-medium text-ink-2">
              Spoken answer context
            </Label>
            <input
              type="hidden"
              name="knowledge_id"
              value={knowledgeId === "none" ? "" : knowledgeId}
            />
            <Select value={knowledgeId} onValueChange={setKnowledgeId}>
              <SelectTrigger
                id="knowledge-context"
                className="h-10 w-full border-line-strong bg-surface-sunken text-xs"
              >
                <SelectValue placeholder="Meeting conversation only" />
              </SelectTrigger>
              <SelectContent className="border-line-strong bg-popover text-foreground">
                <SelectGroup>
                  <SelectItem value="none">Meeting conversation only</SelectItem>
                  {eligibleBases.map((item) => (
                    <SelectItem key={item.id} value={item.id}>
                      {item.name} ({item.ready_count} ready)
                    </SelectItem>
                  ))}
                </SelectGroup>
              </SelectContent>
            </Select>
            <p className="text-[11px] leading-relaxed text-ink-4">
              Everyone in the call can hear answers from an attached base.
              {indexing && " Documents are still indexing."}
            </p>
          </div>
        )}

        <Button
          type="submit"
          disabled={!!busy || active || !recallConfigured}
          className="h-10 w-full rounded-xl bg-primary text-sm font-semibold text-primary-foreground shadow-[0_0_24px_-10px_color-mix(in_srgb,var(--glow)_70%,transparent)] hover:bg-primary/90"
        >
          {busy === "join" ? (
            <>
              <Loader2 data-icon="inline-start" className="animate-spin" />
              Joining call…
            </>
          ) : (
            <>
              <Radio data-icon="inline-start" />
              Join meeting
            </>
          )}
        </Button>
      </form>

      {!recallConfigured ? (
        <div className="mt-4 flex items-center justify-between gap-2 rounded-xl border border-warning/30 bg-warning/10 px-3 py-2.5 text-xs text-warning-ink">
          <span>Recall credentials required.</span>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            className="text-warning-ink-soft hover:bg-warning/20"
            onClick={onOpenSettings}
          >
            <Settings2 data-icon="inline-start" />
            Configure
          </Button>
        </div>
      ) : active ? (
        <p className="mt-3 text-[11px] text-ink-3">
          End the current active call to unlock the single meeting slot.
        </p>
      ) : null}
    </SpotlightCard>
  );
}
