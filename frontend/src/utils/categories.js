import i18n from "../i18n/index.js";

// A category's name in the app language. Default categories have a Tamil
// name in i18n/ta.js, keyed by their `name`; any other category shows the
// name_formatted the server sent.
export function categoryName(category) {
  if (!category) return "";
  return i18n.t(`categories.${category.name}`, { defaultValue: category.name_formatted });
}
