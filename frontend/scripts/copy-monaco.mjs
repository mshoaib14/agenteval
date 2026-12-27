// Serves the code editor from our own origin instead of a CDN, which the content security policy would block.
import { cp, rm } from "node:fs/promises";

const target = new URL("../public/monaco/vs", import.meta.url);
await rm(target, { recursive: true, force: true });
await cp(new URL("../node_modules/monaco-editor/min/vs", import.meta.url), target, { recursive: true });
