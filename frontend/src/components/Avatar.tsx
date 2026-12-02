import type { AvatarOut } from "../types";

/** The few ink colours an avatar can be. The app draws the avatar from the reader's name, so there is no picture to host or moderate. */
export const AVATAR_COLORS: Record<string, string> = {
  ink: "#1f2a44",
  vermilion: "#c0392b",
  forest: "#2f6b4f",
  plum: "#6b3a66",
  ochre: "#9a6a12",
  slate: "#55657a",
};

const SIZES = { sm: "h-6 w-6 text-xs", md: "h-9 w-9 text-base", lg: "h-20 w-20 text-4xl" };

export function Avatar({ avatar, size = "md" }: { avatar?: AvatarOut | null; size?: keyof typeof SIZES }) {
  const color = AVATAR_COLORS[avatar?.color ?? "ink"] ?? AVATAR_COLORS.ink;
  return (
    <span aria-hidden className={`inline-flex shrink-0 items-center justify-center rounded-full font-serif font-bold text-white ${SIZES[size]}`} style={{ backgroundColor: color }}>
      {avatar?.initial ?? "?"}
    </span>
  );
}
