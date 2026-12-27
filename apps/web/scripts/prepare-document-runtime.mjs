import { copyFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const distribution = dirname(require.resolve("@huggingface/transformers"));
const output = fileURLToPath(new URL("../public/document-models/runtime-3.8.1/", import.meta.url));

await mkdir(output, { recursive: true });
await Promise.all([
  "transformers.min.js",
  "ort-wasm-simd-threaded.jsep.mjs",
  "ort-wasm-simd-threaded.jsep.wasm",
].map((file) => copyFile(join(distribution, file), join(output, file))));
await copyFile(join(distribution, "..", "LICENSE"), join(output, "LICENSE-TransformersJS"));
