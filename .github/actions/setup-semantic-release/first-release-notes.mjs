// Project:   HyperI CI
// File:      .github/actions/setup-semantic-release/first-release-notes.mjs
// Purpose:   Render a tag-less repo's first release notes into CHANGELOG.md
//
// License:   BUSL-1.1 -- HYPERI PTY LIMITED
// Copyright: (c) 2026 HYPERI PTY LIMITED
//
// Runs the notes and changelog steps of .releaserc.json, which tag-head skips.
// Usage: node first-release-notes.mjs <version> <repository-url>

import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

const SEPARATOR = "\n\n";
const RECORD = "\x1e";
const FIELD = "\x00";

const [version, repositoryUrl] = process.argv.slice(2);
if (!version || !repositoryUrl) {
  console.error("usage: first-release-notes.mjs <version> <repository-url>");
  process.exit(2);
}

const config = JSON.parse(readFileSync(".releaserc.json", "utf8"));
const plugins = config.plugins.map((entry) => (Array.isArray(entry) ? entry : [entry, {}]));
const gitHead = execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim();
const log = execFileSync("git", ["log", "--format=%H%x00%B%x1e", "HEAD"], {
  encoding: "utf8",
  maxBuffer: 256 * 1024 * 1024,
});
const commits = log
  .split(RECORD)
  .filter((record) => record.includes(FIELD))
  .map((record) => {
    const [hash, message] = record.trim().split(FIELD);
    return { hash, message: message.trim(), commit: { long: hash, short: hash.slice(0, 7) } };
  });

const gitTag = config.tagFormat.replace("${version}", version);
const context = {
  cwd: process.cwd(),
  env: process.env,
  stdout: process.stdout,
  stderr: process.stderr,
  logger: { log: console.log, warn: console.warn, error: console.error, success: console.log },
  commits,
  lastRelease: {},
  nextRelease: { version, gitTag, gitHead, name: gitTag },
  options: { ...config, repositoryUrl },
};

const notes = [];
for (const [name, pluginConfig] of plugins) {
  const plugin = await import(name);
  if (typeof plugin.generateNotes === "function") {
    notes.push(await plugin.generateNotes(pluginConfig, context));
  }
}
context.nextRelease.notes = notes.filter(Boolean).join(SEPARATOR);

const changelog = plugins.find(([name]) => name === "@semantic-release/changelog");
if (changelog) {
  const plugin = await import(changelog[0]);
  await plugin.prepare(changelog[1], context);
}
console.log(`Rendered ${gitTag} notes from ${commits.length} commit(s)`);
