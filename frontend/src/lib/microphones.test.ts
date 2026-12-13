import { beforeEach, describe, expect, it } from "vitest";
import { micConstraints, saveMicrophone, savedMicrophone } from "./microphones";

const store = new Map<string, string>();
globalThis.localStorage = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
  clear: () => store.clear(),
  key: () => null,
  length: 0,
} as Storage;

describe("microphone choice", () => {
  beforeEach(() => store.clear());

  it("asks for the chosen device and natural sound", () => {
    expect(micConstraints("abc")).toMatchObject({ deviceId: { exact: "abc" }, noiseSuppression: false });
    expect(micConstraints("")).not.toHaveProperty("deviceId");
  });

  it("remembers the choice and forgets it for the system default", () => {
    saveMicrophone("studio");
    expect(savedMicrophone()).toBe("studio");
    saveMicrophone("");
    expect(savedMicrophone()).toBe("");
  });
});
