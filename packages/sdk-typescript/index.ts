import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";

/** OpenMeet refused. The message says why. */
export class OpenMeetError extends Error {}

export type Caption = { at: number; speaker: string; text: string };
export type Turn = { turn_id: string; status: string; text: string };
export type Question = {
  id: string;
  text: string;
  captions: Caption[];
  answer: (text: string, sources?: string[]) => Promise<Turn>;
};
/** A task of yours that people stopped or said something about. */
export type TaskNews = { task_id: string; title: string; status: string; messages?: string[] };
/** OpenMeet hands these over once, while you wait for a question. */
export type Handlers = {
  /** A private message from your operator. */
  onMessage?: (text: string) => unknown;
  onTask?: (task: TaskNews) => unknown;
};
type Waited = {
  question_id?: string;
  question: string | null;
  recent_captions?: Caption[];
  in_meeting?: boolean;
  messages?: string[];
  task_news?: TaskNews[];
};

/** Let your agent take part in meetings through OpenMeet. A thin layer over its MCP server. */
export class OpenMeet {
  private constructor(private client: Client) {}

  /** Use the token from the console's Agents page. */
  static async connect(token: string, url = "http://127.0.0.1:8000/mcp"): Promise<OpenMeet> {
    const client = new Client({ name: "openmeet-sdk", version: "0.1.0" });
    await client.connect(
      new StreamableHTTPClientTransport(new URL(url), { requestInit: { headers: { Authorization: `Bearer ${token}` } } }),
    );
    return new OpenMeet(client);
  }

  close = () => this.client.close();

  /** Any OpenMeet tool, by name. */
  async call<T = Record<string, unknown>>(tool: string, args: Record<string, unknown> = {}): Promise<T> {
    // wait_for_question and speak hold a request open for up to 50 seconds.
    const result = await this.client.callTool({ name: tool, arguments: args }, { timeout: 70_000 });
    if (result.isError) {
      const [first] = result.content;
      throw new OpenMeetError(first?.type === "text" ? first.text : `${tool} failed`);
    }
    return (result.structuredContent ?? {}) as T;
  }

  join = (meetingUrl: string, botName = "OpenMeet") =>
    this.call("join_meeting", { meeting_url: meetingUrl, bot_name: botName });
  leave = () => this.call("leave_meeting");
  context = () => this.call("get_meeting_context");

  /** Ask to say something. The status shows whether it is queued, waiting for approval, or private. */
  say = (text: string, sources: string[] = [], questionId: string | null = null) =>
    this.call<Turn>("request_to_speak", { text, sources, question_id: questionId, request_id: crypto.randomUUID() });

  /** Each question people ask this agent, until it is no longer in the meeting. */
  async *questions({ onMessage, onTask }: Handlers = {}): AsyncGenerator<Question, void> {
    let seen: string | undefined;
    while (true) {
      const found = await this.call<Waited>("wait_for_question");
      for (const text of found.messages ?? []) await onMessage?.(text);
      for (const task of found.task_news ?? []) await onTask?.(task);
      const id = found.question_id;
      if (id && id === seen) {
        await new Promise((resolve) => setTimeout(resolve, 500)); // Not answered yet, so OpenMeet offers it again.
      } else if (id) {
        seen = id;
        yield {
          id,
          text: found.question ?? "",
          captions: found.recent_captions ?? [],
          answer: (text, sources) => this.say(text, sources, id),
        };
      } else if (!found.in_meeting) return;
    }
  }
}
