// Names of accounts and categories come from the server as `name`, stored
// exactly as typed (any language), so they are shown as they are.
export function categoryName(category) {
  return category?.name ?? "";
}

export function isExpenseCategory(category) {
  return category?.kind === "EXPENSE";
}

// The key that picks a category's icon file and colour: its name in lower
// case with spaces and "&" turned into "_" ("Food & dining" -> "food_dining").
// The server has no stable key field yet (see API_REQUESTS.md), so a renamed
// category falls back to the default icon.
export function categoryKey(category) {
  return (category?.name ?? "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "");
}
