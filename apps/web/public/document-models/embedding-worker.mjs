import { env, pipeline } from "./runtime-3.8.1/transformers.min.js";

const model = "minilm-l6-v2-q8-751bff3";
env.allowLocalModels = true;
env.allowRemoteModels = false;
env.localModelPath = new URL("./", import.meta.url).href;
env.useBrowserCache = true;
env.backends.onnx.wasm.wasmPaths = new URL("./runtime-3.8.1/", import.meta.url).href;
env.backends.onnx.wasm.numThreads = 1;
env.backends.onnx.wasm.proxy = false;

let extractor;
let queue = Promise.resolve();

self.onmessage = ({ data: { id, texts } }) => {
  queue = queue.then(async () => {
    try {
      extractor ??= await pipeline("feature-extraction", model, {
        device: "wasm",
        dtype: "q8",
      });
      const output = texts.length
        ? await extractor(texts, { pooling: "mean", normalize: true })
        : null;
      self.postMessage({ id, vectors: output?.tolist() ?? [] });
    } catch {
      self.postMessage({ id, error: "Browser embedding model is unavailable." });
    }
  });
};
