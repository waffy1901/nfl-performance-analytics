import { mkdir, readFile, writeFile } from "node:fs/promises";
import { URL } from "node:url";
import Ajv from "ajv";
import standalone from "ajv/dist/standalone/index.js";

const schemaUrl = new URL("../../../contracts/v1/snapshot.schema.json", import.meta.url);
const schema = JSON.parse(await readFile(schemaUrl, "utf8"));
const output = new URL("./generated/", import.meta.url);

const ajv = new Ajv({ code: { source: true } });
const validate = ajv.compile(schema);

await mkdir(output, { recursive: true });
await Promise.all([
  writeFile(new URL("validate-snapshot.cjs", output), standalone.default(ajv, validate)),
  writeFile(
    new URL("validate-snapshot.d.cts", output),
    "export default function validateSnapshot(value: unknown): boolean;\n",
  ),
]);
