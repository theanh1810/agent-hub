import * as fs from "fs";
import * as path from "path";

const BASE = path.resolve("data");

export function flaggedArgv(): string {
  const name = process.argv[2];
  // ruleid: agent-hub-path-trust-js
  return fs.readFileSync(path.join(BASE, name), "utf8");
}

export function flaggedBody(req: { body: { file: string } }): void {
  const target = path.join(BASE, req.body.file);
  // ruleid: agent-hub-path-trust-js
  fs.writeFileSync(target, "x");
}

export function cleanResolved(req: { query: { file: string } }): string {
  const target = path.resolve(BASE, req.query.file);
  if (!target.startsWith(BASE + path.sep)) {
    throw new Error("outside base");
  }
  // ok: agent-hub-path-trust-js
  return fs.readFileSync(target, "utf8");
}
