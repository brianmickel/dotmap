// The only way build files enter the viewer: parsed against the build contract, so the rest of the
// code can trust their types. The checks are compiled from the same schema the pipeline validates with.
import type { Index, Manifest } from "./contract";
import { type Validator, validateIndex, validateManifest } from "./contract-validate.js";

function problems(validate: Validator): string {
  return (validate.errors ?? []).slice(0, 3).map(e => `${e.instancePath || "(top)"} ${e.message ?? "is invalid"}`).join("; ");
}

function isIndex(data: unknown): data is Index {
  return validateIndex(data);
}

function isManifest(data: unknown): data is Manifest {
  return validateManifest(data);
}

export function parseIndex(data: unknown): Index {
  if (!isIndex(data)) throw new Error(`the layer index breaks the build contract: ${problems(validateIndex)}`);
  return data;
}

export function parseManifest(data: unknown): Manifest {
  if (!isManifest(data)) throw new Error(`the manifest breaks the build contract: ${problems(validateManifest)}`);
  return data;
}
