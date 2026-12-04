export function boardKey(board) {
  const stage = board.stage.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `${board.firstMatch.slice(0, 10)}-${stage}-${board.commit.slice(0, 8)}`;
}
