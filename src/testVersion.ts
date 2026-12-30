/** What the fork's release workflow publishes next to the newest test version. */
export interface TestVersion {
  version: string;
  sha256: string;
  artifact: string;
}

/** The parts of "0.2.0-test.5" that order test versions, or null for any other version. */
function parts(version: string): number[] | null {
  const match = /^(\d+)\.(\d+)\.(\d+)-test\.(\d+)$/.exec(version);
  return match && match.slice(1).map(Number);
}

/** True if `other` is a later test version than `installed`. */
export function isNewer(other: string, installed: string): boolean {
  const a = parts(other);
  const b = parts(installed);
  if (!a || !b) return false;
  const i = a.findIndex((n, k) => n !== b[k]);
  return i >= 0 && a[i] > b[i];
}

/** Checks the published file, so that Decky is never handed half a request. */
export function readTestVersion(data: unknown): TestVersion {
  const { version, sha256, artifact } = (data ?? {}) as Partial<TestVersion>;
  if (
    typeof version !== "string" || !parts(version) ||
    typeof sha256 !== "string" || !/^[0-9a-f]{64}$/.test(sha256) ||
    typeof artifact !== "string" || !artifact.startsWith("https://")
  ) {
    throw new Error("latest.json");
  }
  return { version, sha256, artifact };
}
