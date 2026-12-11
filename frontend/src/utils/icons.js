// Which icon and colour to show for a category or an account.
import { categoryKey } from "./categories.js";
import TagIcon from "../assets/svgs/tag.svg?react";
import CashIcon from "../assets/svgs/cash.svg?react";
import BankIcon from "../assets/svgs/bank.svg?react";
import CardIcon from "../assets/svgs/card.svg?react";
import WalletIcon from "../assets/svgs/wallet.svg?react";
import UpiIcon from "../assets/svgs/upi.svg?react";
import LoanIcon from "../assets/svgs/loan.svg?react";
import InvestmentIcon from "../assets/svgs/investment.svg?react";

// Category icons are found by file name: a category whose key (see
// categoryKey) is "food_dining" uses assets/svgs/categories/food_dining.svg.
// To give a new category an icon, add a file with that name there.
const categoryFiles = import.meta.glob("../assets/svgs/categories/*.svg", {
  query: "?react",
  import: "default",
  eager: true,
});
const CATEGORY_ICONS = Object.fromEntries(
  Object.entries(categoryFiles).map(([path, Icon]) => [path.split("/").pop().replace(".svg", ""), Icon])
);

// Colour per category, keyed by the same key. Dark enough to stay clear on
// the pale tint drawn behind the icon (see .opt-ico in styles.css).
const CATEGORY_COLORS = {
  food_dining: "#c2410c",
  groceries: "#15803d",
  vegetables_fruits: "#4d7c0f",
  milk_dairy: "#0e7490",
  house_rent: "#9a3412",
  bills_utilities: "#a21caf",
  travel: "#1d4ed8",
  fuel: "#6d28d9",
  medical: "#be123c",
  education: "#4338ca",
  shopping: "#be185d",
  clothes: "#7e22ce",
  household_items: "#a16207",
  personal_care: "#db2777",
  gift_donation: "#b91c1c",
  emi_loan_payments: "#b45309",
  interest_paid: "#9f1239",
  insurance: "#0f766e",
  taxes: "#334155",
  entertainment: "#c026d3",
  repairs_maintenance: "#57534e",
  bank_charges: "#1e40af",
  other_expenses: "#475569",
  salary: "#4338ca",
  pension: "#0f766e",
  interest: "#15803d",
  government_benefit: "#b45309",
  gift_received: "#be185d",
  refund_cashback: "#0e7490",
  sold_items: "#6d28d9",
  other_income: "#475569",
};
const DEFAULT_COLOR = "#475569"; // grey

// Each account entry pairs an icon with its colour, keyed by account type.
const icon = (Icon, color) => ({ Icon, color });
const ACCOUNT_ICONS = {
  CASH: icon(CashIcon, "#15803d"), // green
  BANK: icon(BankIcon, "#1d4ed8"), // blue
  DEBIT_CARD: icon(CardIcon, "#0e7490"), // cyan
  UPI: icon(UpiIcon, "#6d28d9"), // violet
  CREDIT_CARD: icon(CardIcon, "#b45309"), // amber
  LOAN: icon(LoanIcon, "#be123c"), // red
  INVESTMENT: icon(InvestmentIcon, "#0f766e"), // teal
};
const DEFAULT_ACCOUNT_ICON = icon(WalletIcon, DEFAULT_COLOR);

/** Returns { Icon, color } for a category. One with no icon file gets the grey tag. */
export function categoryIcon(category) {
  return {
    Icon: CATEGORY_ICONS[categoryKey(category)] ?? TagIcon,
    color: CATEGORY_COLORS[categoryKey(category)] ?? DEFAULT_COLOR,
  };
}

/** Returns { Icon, color } for an account. Types not listed get the grey wallet. */
export function accountIcon(account) {
  return ACCOUNT_ICONS[account.type] ?? DEFAULT_ACCOUNT_ICON;
}
