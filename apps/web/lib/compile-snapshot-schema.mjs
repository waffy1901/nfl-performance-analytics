import { mkdir, readFile, writeFile } from "node:fs/promises";
import { URL } from "node:url";
import Ajv from "ajv";
import standalone from "ajv/dist/standalone/index.js";

const output = new URL("./generated/", import.meta.url);

const ajv = new Ajv({ code: { source: true } });

await mkdir(output, { recursive: true });
for (const name of ["snapshot", "history-index", "history", "history-passing-replay"]) {
  const schemaUrl = new URL(`../../../contracts/v1/${name}.schema.json`, import.meta.url);
  const schema = JSON.parse(await readFile(schemaUrl, "utf8"));
  const validate = ajv.compile(schema);
  await Promise.all([
    writeFile(new URL(`validate-${name}.cjs`, output), standalone.default(ajv, validate)),
    writeFile(
      new URL(`validate-${name}.d.cts`, output),
      "export default function validate(value: unknown): boolean;\n",
    ),
  ]);
}
