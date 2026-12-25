// Starts the real lab on a free port with its own empty data folder, and stops all of it again.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export async function startLab() {
  const root = new URL("../../", import.meta.url).pathname;
  const data = mkdtempSync(join(tmpdir(), "glassbox-ui-"));
  // Port 0: the system picks a free one, and the server prints it.
  const lab = spawn(process.env.PYTHON ?? "python3", ["-m", "lab.server", "--port", "0"], { cwd: root, env: { ...process.env, GLASSBOX_DATA: data, PYTHONUNBUFFERED: "1" }, stdio: ["ignore", "pipe", "inherit"] });
  const url = await new Promise<string>((ok, no) => {
    lab.stdout.on("data", (d) => { const at = /http:\/\/\S+/.exec(String(d)); if (at) ok(at[0]); });
    lab.on("exit", (code) => no(new Error(`the lab stopped with ${code}`)));
  });
  return {
    url,
    close: async () => {
      // SIGINT, so the lab stops its own workers and services before it goes.
      const gone = new Promise((ok) => lab.on("exit", ok));
      lab.kill("SIGINT");
      await gone;
      rmSync(data, { recursive: true, force: true });
    },
  };
}
