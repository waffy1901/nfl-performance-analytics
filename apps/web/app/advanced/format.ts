import type { Efficiency } from "../../lib/history";

const signed = new Intl.NumberFormat("en-US", { minimumFractionDigits: 3, maximumFractionDigits: 3, signDisplay: "exceptZero" });
const percentage = new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const count = new Intl.NumberFormat("en-US");

export const epa = signed.format;
export const percent = percentage.format;
export function playCount(stats: Efficiency) {
  return `${count.format(stats.rated_plays)} / ${count.format(stats.eligible_plays)}`;
}
