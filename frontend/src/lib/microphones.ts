import { useCallback, useEffect, useRef, useState } from "react";

/** The creator's chosen microphone (webcam, headset, studio mic…), remembered on this computer. */
const KEY = "ytc.microphone";

export type Microphone = { id: string; label: string };

export function savedMicrophone(): string {
  return localStorage.getItem(KEY) ?? "";
}

export function saveMicrophone(id: string): void {
  if (id) localStorage.setItem(KEY, id);
  else localStorage.removeItem(KEY);
}

/** Audio settings for the voice sample: the chosen device, natural sound (no noise suppression). */
export function micConstraints(id: string): MediaTrackConstraints {
  return {
    ...(id ? { deviceId: { exact: id } } : {}),
    echoCancellation: false,
    noiseSuppression: false,
    autoGainControl: true,
  };
}

/** Opens the chosen microphone; an unplugged one falls back to the system default. */
export async function openMicrophone(id: string): Promise<{ stream: MediaStream; fallback: boolean }> {
  try {
    return { stream: await navigator.mediaDevices.getUserMedia({ audio: micConstraints(id) }), fallback: false };
  } catch (err) {
    if (!id) throw err;
    return { stream: await navigator.mediaDevices.getUserMedia({ audio: micConstraints("") }), fallback: true };
  }
}

/** Input devices with names (the names appear only after the microphone was allowed once). */
export function useMicrophones() {
  const [mics, setMics] = useState<Microphone[]>([]);
  const [selected, setSelected] = useState(savedMicrophone);

  const refresh = useCallback(async (ask = false) => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    let devices = await navigator.mediaDevices.enumerateDevices();
    const unnamed = devices.some((d) => d.kind === "audioinput" && !d.label);
    if (unnamed && ask) {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ audio: true });
        s.getTracks().forEach((t) => t.stop());
        devices = await navigator.mediaDevices.enumerateDevices();
      } catch {
        /* no permission: the list stays without names */
      }
    }
    const inputs = devices
      .filter((d) => d.kind === "audioinput" && d.deviceId && d.deviceId !== "default" && d.deviceId !== "communications")
      .map((d, i) => ({ id: d.deviceId, label: d.label || `Mikrofon ${i + 1}` }));
    setMics(inputs);
    // before the microphone is allowed the devices have no ids: keep the remembered choice
    if (inputs.length) setSelected((cur) => (cur && !inputs.some((m) => m.id === cur) ? "" : cur));
  }, []);

  useEffect(() => {
    void refresh(); // names come once the microphone was allowed (when the list opens)
    const onChange = () => void refresh();
    navigator.mediaDevices?.addEventListener?.("devicechange", onChange);
    return () => navigator.mediaDevices?.removeEventListener?.("devicechange", onChange);
  }, [refresh]);

  const choose = (id: string) => {
    setSelected(id);
    saveMicrophone(id);
  };
  return { mics, selected, choose, refresh };
}

/** Live input level 0–1 of a stream (for the meter while testing or recording). */
export function useLevel(stream: MediaStream | null): number {
  const [level, setLevel] = useState(0);
  const frame = useRef(0);
  useEffect(() => {
    if (!stream) {
      setLevel(0);
      return;
    }
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    const tick = () => {
      analyser.getFloatTimeDomainData(data);
      let peak = 0;
      for (const v of data) peak = Math.max(peak, Math.abs(v));
      setLevel((prev) => Math.max(peak, prev * 0.85)); // fast up, slow down
      frame.current = requestAnimationFrame(tick);
    };
    tick();
    return () => {
      cancelAnimationFrame(frame.current);
      void ctx.close();
    };
  }, [stream]);
  return level;
}
