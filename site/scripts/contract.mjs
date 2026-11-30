// Generates the viewer's side of the build contract from dotmap/contract/build.schema.json:
//   src/contract.ts            the types (json-schema-to-typescript)
//   src/contract-validate.js   validators compiled ahead of time (Ajv standalone, no schema at runtime)
// CI regenerates both and fails if they differ from what is committed.
import { readFile, writeFile } from "node:fs/promises";
import { compile } from "json-schema-to-typescript";
import Ajv2020 from "ajv/dist/2020.js";
import standaloneCode from "ajv/dist/standalone/index.js";

const BANNER = "// Generated from dotmap/contract/build.schema.json by `npm run contract`. Do not edit.";
const schema = JSON.parse(await readFile(new URL("../../dotmap/contract/build.schema.json", import.meta.url), "utf8"));

const types = await compile(schema, "Build", {
  bannerComment: BANNER, unreachableDefinitions: true, additionalProperties: false, format: true,
});
await writeFile(new URL("../src/contract.ts", import.meta.url), types);

const ajv = new Ajv2020({ code: { source: true, esm: true, lines: true }, strict: true, allErrors: true, unicode: false });  // unicode: false avoids a require() the browser lacks
ajv.addSchema(schema);
const code = standaloneCode(ajv, {
  validateIndex: `${schema.$id}#/$defs/Index`,
  validateManifest: `${schema.$id}#/$defs/Manifest`,
});
if (code.includes("require(")) throw new Error("the compiled validators call require(), which browsers lack");
await writeFile(new URL("../src/contract-validate.js", import.meta.url), `${BANNER}\n${code}`);
