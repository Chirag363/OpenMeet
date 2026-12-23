import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Session } from "@/lib/api";

/** OpenMeet itself, or an agent in the call. */
export function AgentPicker({
  label,
  agents,
  value,
  onChange,
}: {
  label: string;
  agents: Session["agents"];
  value: string;
  onChange: (id: string) => void;
}) {
  const chosen = agents.some((agent) => agent.id === value) ? value : "openmeet"; // It may have left.
  return (
    <div className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
      <span aria-hidden="true">{label}</span>
      <Select value={chosen} onValueChange={onChange}>
        <SelectTrigger aria-label={label} className="h-9 w-full border-line-strong bg-surface-sunken text-sm font-normal text-foreground">
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="border-line-strong bg-popover text-foreground">
          <SelectGroup>
            {[{ id: "openmeet", name: "OpenMeet" }, ...agents].map((agent) => (
              <SelectItem key={agent.id} value={agent.id}>
                {agent.name}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
    </div>
  );
}
