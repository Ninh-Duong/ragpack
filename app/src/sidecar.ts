// Runs the bundled ragpack executable; every call returns parsed JSON or throws its error message.
import { Child, Command } from "@tauri-apps/plugin-shell";
import { join, resourceDir } from "@tauri-apps/api/path";

let env: Record<string, string> | undefined;

async function sidecarEnv(): Promise<Record<string, string>> {
  env ??= { RAGPACK_ASSETS: await join(await resourceDir(), "assets") };
  return env;
}

export async function run<T>(args: string[]): Promise<T> {
  const out = await Command.create("ragpack", [...args, "--json"], { env: await sidecarEnv() }).execute();
  let data: any = {};
  try {
    data = out.stdout.trim() ? JSON.parse(out.stdout) : {};
  } catch {
    throw new Error(out.stderr.trim() || "ragpack returned unreadable output");
  }
  if (out.code !== 0) throw new Error(data.error ?? (out.stderr.trim() || "ragpack failed"));
  return data as T;
}

export async function runWithInput<T>(args: string[], input: string): Promise<T> {
  const cmd = Command.create("ragpack", [...args, "--json"], { env: await sidecarEnv() });
  let stdout = "";
  cmd.stdout.on("data", (line) => (stdout += line));
  const done = new Promise<number>((resolve) => cmd.on("close", (e) => resolve(e.code ?? 1)));
  const child = await cmd.spawn();
  await child.write(input + "\n");
  const code = await done;
  const data = stdout.trim() ? JSON.parse(stdout) : {};
  if (code !== 0) throw new Error(data.error ?? "ragpack failed");
  return data as T;
}

export interface Stream {
  child: Child;
  done: Promise<number>;
}

/** Runs a command that prints one JSON object per line, calling onLine for each. */
export async function stream(args: string[], onLine: (obj: any) => void): Promise<Stream> {
  const cmd = Command.create("ragpack", [...args, "--json"], { env: await sidecarEnv() });
  cmd.stdout.on("data", (line) => {
    const text = line.trim();
    if (text) onLine(JSON.parse(text));
  });
  const done = new Promise<number>((resolve) => cmd.on("close", (e) => resolve(e.code ?? 1)));
  return { child: await cmd.spawn(), done };
}
