// Packaged DeepSeek Harness headless entrypoint.
// A caller may start a new session or explicitly resume an existing session;
// session age/reuse is recorded evidence, not an acceptance gate.
import path from "node:path";
import { pathToFileURL } from "node:url";

const installRoot = process.env.NEURALIFE_DSH_INSTALL_ROOT ||
  "C:\\Users\\Ait\\AppData\\Local\\Programs\\DeepSeek Harness";
const resources = path.join(installRoot, "resources");
const cliPath = path.join(resources, "app.asar", "dsh", "node_modules",
  "@deepseek-ai", "dsh-desktop-host", "lib", "cli.js");
const runtimePath = path.join(resources, "runtime");
const requested = process.argv.slice(2);

if (requested.includes("--profile")) {
  process.stderr.write("Profile override refused: this adapter is fixed to the headless profile.\n");
  process.exitCode = 64;
} else {
  const helpOnly = requested.includes("--help") || requested.includes("-h");
  process.argv = [process.argv[0], process.argv[1], "--profile", "headless",
    ...(helpOnly ? requested : ["--json", ...requested])];
  const module = await import(pathToFileURL(cliPath).href);
  if (typeof module.runDesktopCli !== "function") {
    throw new Error("Packaged DeepSeek CLI does not export runDesktopCli");
  }
  await module.runDesktopCli(runtimePath);
}
