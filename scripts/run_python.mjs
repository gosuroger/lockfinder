// Runs Python from the project's .venv when present (falls back to the system interpreter).
// Usage: node scripts/run_python.mjs --setup | <python args...>
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const isWindows = process.platform === "win32";
const venvPython = join(root, ".venv", isWindows ? "Scripts" : "bin", isWindows ? "python.exe" : "python");
const systemPython = isWindows ? "python" : "python3";

function run(command, args) {
  const result = spawnSync(command, args, {
    cwd: root,
    stdio: "inherit",
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
  });
  if (result.error) {
    console.error(`Nie można uruchomić „${command}”: ${result.error.message}`);
    console.error("Zainstaluj Python 3.13 i uruchom: npm run setup:rooms");
    return 1;
  }
  return result.status ?? 1;
}

const args = process.argv.slice(2);
if (args[0] === "--setup") {
  if (!existsSync(venvPython)) {
    const status = run(systemPython, ["-m", "venv", ".venv"]);
    if (status !== 0) process.exit(status);
  }
  process.exit(run(venvPython, ["-m", "pip", "install", "-r", join("scripts", "requirements-dev.txt")]));
}

process.exit(run(existsSync(venvPython) ? venvPython : systemPython, args));
