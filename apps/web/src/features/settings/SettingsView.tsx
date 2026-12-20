"use client";

import { FormEvent } from "react";
import type { Settings } from "../../lib/api";

export function SettingsView({
  settings,
  busy,
  active,
  onSave,
  onCheck,
}: {
  settings: Settings;
  busy: string;
  active: boolean;
  onSave: (event: FormEvent<HTMLFormElement>) => void;
  onCheck: () => void;
}) {
  return (
    <div className="columns settings-grid">
      <section className="panel">
        <h2>Provider settings</h2>
        <div className="provider-status">
          <span>Recall</span>
          <span>{settings.recall_configured ? "Configured" : "Setup needed"}</span>
        </div>
        <div className="provider-status">
          <span>OpenAI</span>
          <span>{settings.openai_configured ? "Configured" : "Setup needed"}</span>
        </div>
        <form onSubmit={onSave}>
          <label>
            Recall region
            <select name="recall_region" defaultValue={settings.recall_region}>
              <option value="us-west-2">US West</option>
              <option value="us-east-1">US East</option>
              <option value="eu-central-1">EU Central</option>
              <option value="ap-northeast-1">Japan</option>
            </select>
          </label>
          <label>
            Recall API key
            <input name="recall_api_key" type="password" autoComplete="new-password" required />
          </label>
          <label>
            Recall webhook secret
            <input name="recall_webhook_secret" type="password" autoComplete="new-password" required />
          </label>
          <label>
            OpenAI API key
            <input name="openai_key" type="password" autoComplete="new-password" required />
          </label>
          <button disabled={!!busy || active || !settings.can_save}>Save provider keys</button>
        </form>
        {!settings.can_save && (
          <p className="muted">Set the server encryption key to save credentials here.</p>
        )}
        <button
          className="secondary check"
          disabled={!!busy || !settings.recall_configured || !settings.openai_configured}
          onClick={onCheck}
        >
          {busy === "check" ? "Checking…" : "Check connections"}
        </button>
      </section>
      <section className="panel">
        <h2>Storage</h2>
        <div className="provider-status">
          <span>PostgreSQL</span>
          <span>{settings.database_configured ? "Configured" : "In-memory meetings"}</span>
        </div>
        <div className="provider-status">
          <span>Knowledge bases</span>
          <span>{settings.knowledge_available ? "Enabled" : "Disabled"}</span>
        </div>
        <div className="provider-status">
          <span>Credential encryption</span>
          <span>{settings.can_save ? "Enabled" : "Setup needed"}</span>
        </div>
        <p className="muted">
          Provider keys stay on your server. Recall processes meeting audio, and OpenAI processes
          the text needed for replies, summaries, and indexing.
        </p>
      </section>
    </div>
  );
}
