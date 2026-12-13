/** Saving and picking files: a native dialog in the desktop program, download / file input in the browser. */

export function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error ?? new Error("read"));
    reader.readAsDataURL(blob);
  });
}

function download(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** Returns false when the user cancelled the save dialog. */
export async function saveBlob(blob: Blob, filename: string): Promise<boolean> {
  const api = window.pywebview?.api;
  if (api?.save_binary_file) return api.save_binary_file(filename, await blobToBase64(blob));
  download(blob, filename);
  return true;
}

export async function saveText(text: string, filename: string, type = "text/markdown;charset=utf-8"): Promise<boolean> {
  const api = window.pywebview?.api;
  if (api?.save_text_file) return api.save_text_file(filename, text);
  download(new Blob([text], { type }), filename);
  return true;
}

/** Desktop only: native "Open" dialog returning a local path (null when cancelled or in the browser). */
export async function pickPath(kind: "image" | "video" | "audio" | "folder"): Promise<string | null> {
  const api = window.pywebview?.api;
  if (!api?.open_file) return null;
  return (await api.open_file(kind)) ?? null;
}

export function canPickPaths(): boolean {
  return !!window.pywebview?.api?.open_file;
}
