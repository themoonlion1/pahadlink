export function formatAge(hours) {
  if (hours == null) return null;
  if (hours < 1) return "<1 h old";
  return hours < 48 ? `${Math.round(hours)} h old` : `${Math.round(hours / 24)} days old`;
}

const LEVEL_COLOUR = { High: "#dc2626", Moderate: "#d97706", Low: "#16a34a" };
export const levelColour = (level) => LEVEL_COLOUR[level] || "#64748b";

const INPUT_NAME = { warnings: "official warnings", closures: "road closures", landslides: "landslide records" };
export const missingText = (names) => names.map((n) => INPUT_NAME[n] || n).join(", ");
