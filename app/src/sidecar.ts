// Runs the bundled ragpack executable; every call returns parsed JSON or throws its error message.
import { Child, Command } from "@tauri-apps/plugin-shell";
import { join, resourceDir } from "@tauri-apps/api/path";

let env: Record<string, string> | undefined;

async function sidecarEnv(): Promise<Record<string, string>> {
  env ??= { RAGPACK_ASSETS: await join(await resourceDir(), "assets") };
  return env;
}

/** Runs one command; `input`, when given, is written to its stdin as one line (e.g. an API key). */
export async function run<T>(args: string[], input?: string): Promise<T> {
  const cmd = Command.create("ragpack", [...args, "--json"], { env: await sidecarEnv() });
  let stdout = "";
  let stderr = "";
  cmd.stdout.on("data", (line) => (stdout += line + "\n"));
  cmd.stderr.on("data", (line) => (stderr += line + "\n"));
  const done = new Promise<number>((resolve) => cmd.on("close", (e) => resolve(e.code ?? 1)));
  const child = await cmd.spawn();
  if (input !== undefined) await child.write(input + "\n");
  const code = await done;
  let data: any = {};
  try {
    data = stdout.trim() ? JSON.parse(stdout) : {};
  } catch {
    throw new Error(stderr.trim() || "ragpack returned unreadable output");
  }
  if (code !== 0) throw new Error(data.error ?? (stderr.trim() || "ragpack failed"));
  return data as T;
}

export interface Stream {
  child: Child;
  done: Promise<number>;
}

/** Runs a command that prints one JSON object per line, calling onLine for each. `input` as in run. */
export async function stream(args: string[], onLine: (obj: any) => void, input?: string): Promise<Stream> {
  const cmd = Command.create("ragpack", [...args, "--json"], { env: await sidecarEnv() });
  cmd.stdout.on("data", (line) => {
    const text = line.trim();
    if (text) onLine(JSON.parse(text));
  });
  const done = new Promise<number>((resolve) => cmd.on("close", (e) => resolve(e.code ?? 1)));
  const child = await cmd.spawn();
  if (input !== undefined) await child.write(input + "\n");
  return { child, done };
}
