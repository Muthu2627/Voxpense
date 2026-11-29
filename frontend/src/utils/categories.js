import i18n from "../i18n/index.js";

// A category the app created has a `key` ("food_dining") and is shown in the app
// language (`categoryNames` in the i18n files; English falls back to its stored
// name). A category the user created has no key and is shown exactly as typed.
export function categoryName(category) {
  if (!category) return "";
  if (category.key) return i18n.t(`categoryNames.${category.key}`, { defaultValue: category.name });
  return category.name ?? "";
}

export function isExpenseCategory(category) {
  return category?.kind === "EXPENSE";
}

// The key that picks a category's icon file and colour. System categories have
// it from the server; for others it is made from the name ("Food & dining" ->
// "food_dining"), which only finds an icon if the name happens to match one.
export function categoryKey(category) {
  if (category?.key) return category.key;
  return (category?.name ?? "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "");
}
