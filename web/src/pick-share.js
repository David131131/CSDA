import { boardKey } from "../pickem/identity.js";
import { localizedPage } from "./i18n.js";

export function sharedPicks(fragment) {
  if (!fragment.startsWith("#picks=")) return undefined;
  const match = /^#picks=1(?:\.[0-9]{1,8}){10}$/.exec(fragment);
  if (!match) return null;
  return fragment.slice(9).split(".").map(id => Number(id) || null);
}

export function shareUrl(board, picks) {
  const url = new URL(localizedPage(`pickem/${boardKey(board)}/`));
  if (board.usesMatrix && board.matrixMode === "replay") url.searchParams.set("odds", "matrix");
  url.hash = "picks=1." + picks.map(id => id ?? 0).join(".");
  return url.href;
}
