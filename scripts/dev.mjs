import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const localPython = path.resolve(root, "..", ".venv", "Scripts", "python.exe");
const python = existsSync(localPython) ? localPython : "python";
const cli = process.argv.slice(2);
const streamlitArgs = ["-m", "streamlit", "run", "app.py", "--server.headless", "true"];

for (let index = 0; index < cli.length; index += 1) {
  const argument = cli[index];
  const [name, inlineValue] = argument.split("=", 2);
  if (name !== "--host" && name !== "--port") continue;
  const value = inlineValue ?? cli[++index];
  if (!value) continue;
  streamlitArgs.push(name === "--host" ? "--server.address" : "--server.port", value);
}

const child = spawn(python, streamlitArgs, {
  cwd: root,
  stdio: "inherit",
  env: { ...process.env, STREAMLIT_BROWSER_GATHER_USAGE_STATS: "false" },
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => child.kill(signal));
}
child.on("exit", (code, signal) => {
  process.exitCode = code ?? (signal ? 1 : 0);
});
child.on("error", (error) => {
  console.error(`Не удалось запустить Streamlit: ${error.message}`);
  process.exitCode = 1;
});
