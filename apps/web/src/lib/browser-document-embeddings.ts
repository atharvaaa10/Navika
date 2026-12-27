export const BROWSER_DOCUMENT_MODEL = "minilm-l6-v2-q8-751bff3-passages";

const MAX_FOCUSED_PASSAGES = 8;

export function focusedDocumentPassages(text: string): string[] {
  const parts = text.split(/\n+|(?<=[.!?])\s+/).map((part) => part.trim())
    .filter((part) => part.length >= 24 || /:\s*\S/.test(part));
  if (parts.length < 2) return [];

  const count = Math.min(parts.length, MAX_FOCUSED_PASSAGES);
  return Array.from({ length: count }, (_, index) => {
    const start = Math.floor(index * parts.length / count);
    const end = Math.floor((index + 1) * parts.length / count);
    return parts.slice(start, end).join(" ");
  });
}

type WorkerRequest = {
  resolve: (vectors: number[][]) => void;
  reject: (error: Error) => void;
  timer: ReturnType<typeof setTimeout>;
};

export class BrowserDocumentEmbeddings {
  private readonly worker: Worker;
  private readonly pending = new Map<number, WorkerRequest>();
  private nextId = 0;
  private closed = false;

  constructor() {
    this.worker = new Worker("/document-models/embedding-worker.mjs", { type: "module" });
    this.worker.onmessage = ({ data }: MessageEvent<{ id: number; error?: string; vectors?: number[][] }>) => {
      const request = this.pending.get(data.id);
      if (!request) return;
      clearTimeout(request.timer);
      this.pending.delete(data.id);
      if (data.vectors) request.resolve(data.vectors);
      else request.reject(new Error(data.error ?? "Browser embedding failed"));
    };
    this.worker.onerror = () => this.close();
    this.worker.onmessageerror = () => this.close();
  }

  embed(texts: string[]): Promise<number[][]> {
    if (this.closed) return Promise.reject(new Error("Browser embedding worker is unavailable"));
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => this.close(), 90_000);
      this.pending.set(id, { resolve, reject, timer });
      this.worker.postMessage({ id, texts });
    });
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.worker.terminate();
    for (const request of this.pending.values()) {
      clearTimeout(request.timer);
      request.reject(new Error("Browser embedding worker closed"));
    }
    this.pending.clear();
  }
}
