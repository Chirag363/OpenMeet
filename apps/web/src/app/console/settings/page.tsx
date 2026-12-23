"use client";

import type { FormEvent } from "react";
import { toast } from "sonner";
import { useConsole } from "@/features/console/ConsoleProvider";
import { SettingsView } from "@/features/settings/SettingsView";
import { api, type Settings } from "@/lib/api";

export default function SettingsPage() {
  const { settings, setSettings, live, busy, perform } = useConsole();

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const keys = Object.fromEntries(new FormData(form));
    void perform("settings", async () => {
      setSettings(await api<Settings>("settings", "PUT", keys));
      for (const field of form.querySelectorAll<HTMLInputElement>("input[data-secret]")) field.value = "";
      toast.success("Provider settings saved securely");
    });
  }

  return <SettingsView settings={settings} busy={busy} active={live !== null} onSave={save} />;
}
