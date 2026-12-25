// One color of the client's own, made dark enough to be read on white.

const channels = (hex: string): number[] => [1, 3, 5].map((n) => parseInt(hex.slice(n, n + 2), 16));

function contrastWithWhite(rgb: number[]): number {
  const [r = 0, g = 0, b = 0] = rgb.map((c) => { const s = c / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05);
}

const hexOf = (rgb: number[]): string => `#${rgb.map((c) => Math.round(c).toString(16).padStart(2, "0")).join("")}`;

/** The color for buttons and links, and a darker one for when the mouse is on them. Null if it is not a color such as #0a7d5a. */
export function brandColors(value: string | null | undefined): { pen: string; dark: string } | null {
  const hex = (value ?? "").trim().toLowerCase();
  if (!/^#[0-9a-f]{6}$/.test(hex)) return null;
  let rgb = channels(hex);
  while (contrastWithWhite(rgb) < 4.5) rgb = rgb.map((c) => Math.floor(c * 0.94)); // whole numbers, as they are written out: rounding up afterwards made some too light
  return { pen: hexOf(rgb), dark: hexOf(rgb.map((c) => c * 0.75)) };
}
