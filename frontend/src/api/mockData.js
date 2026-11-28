// Sample data for the dummy API. Shapes follow the tables in
// docs/Voxpense_Planning_Notes.md (accounts, categories, transactions).

// Account shape as the server is expected to send it:
//   type             CASH, BANK, DEBIT_CARD, UPI, CREDIT_CARD or OTHER
//   opening_balance  balance when the account was added; negative for money owed
export const accounts = [
  { id: 1, name: "Cash", type: "CASH", opening_balance: 6200, is_default: true },
  { id: 2, name: "Canara Bank", type: "BANK", opening_balance: 22000, is_default: false },
  { id: 3, name: "HDFC Card", type: "CREDIT_CARD", opening_balance: -6400, is_default: false },
];

// Category shape as the server sends it:
//   name            unique underscored key; also the file name of the category's icon
//   name_formatted  the text shown to the user
//   type            "expense" or "income"
export const categories = [
  { id: 1, name: "food_dining", name_formatted: "Food & dining", type: "expense" },
  { id: 2, name: "groceries", name_formatted: "Groceries", type: "expense" },
  { id: 3, name: "vegetables_fruits", name_formatted: "Vegetables & fruits", type: "expense" },
  { id: 4, name: "milk_dairy", name_formatted: "Milk & dairy", type: "expense" },
  { id: 5, name: "house_rent", name_formatted: "House rent", type: "expense" },
  { id: 6, name: "bills_utilities", name_formatted: "Bills & utilities", type: "expense" },
  { id: 7, name: "travel", name_formatted: "Travel", type: "expense" },
  { id: 8, name: "fuel", name_formatted: "Fuel", type: "expense" },
  { id: 9, name: "medical", name_formatted: "Medical", type: "expense" },
  { id: 10, name: "education", name_formatted: "Education", type: "expense" },
  { id: 11, name: "shopping", name_formatted: "Shopping", type: "expense" },
  { id: 12, name: "clothes", name_formatted: "Clothes", type: "expense" },
  { id: 13, name: "household_items", name_formatted: "Household items", type: "expense" },
  { id: 14, name: "personal_care", name_formatted: "Personal care", type: "expense" },
  { id: 15, name: "gift_donation", name_formatted: "Gift & donation", type: "expense" },
  { id: 16, name: "emi_loan_payments", name_formatted: "EMI & loan payments", type: "expense" },
  { id: 17, name: "insurance", name_formatted: "Insurance", type: "expense" },
  { id: 18, name: "taxes", name_formatted: "Taxes", type: "expense" },
  { id: 19, name: "entertainment", name_formatted: "Entertainment", type: "expense" },
  { id: 20, name: "repairs_maintenance", name_formatted: "Repairs & maintenance", type: "expense" },
  { id: 21, name: "bank_charges", name_formatted: "Bank charges", type: "expense" },
  { id: 22, name: "other_expenses", name_formatted: "Other expenses", type: "expense" },
  { id: 23, name: "salary", name_formatted: "Salary", type: "income" },
  { id: 24, name: "pension", name_formatted: "Pension", type: "income" },
  { id: 25, name: "interest", name_formatted: "Interest", type: "income" },
  { id: 26, name: "government_benefit", name_formatted: "Government benefit", type: "income" },
  { id: 27, name: "gift_received", name_formatted: "Gift received", type: "income" },
  { id: 28, name: "refund_cashback", name_formatted: "Refund & cashback", type: "income" },
  { id: 29, name: "sold_items", name_formatted: "Sold items", type: "income" },
  { id: 30, name: "other_income", name_formatted: "Other income", type: "income" },
];

// Sample entries over the last few weeks, dated from today so the lists always
// have something to show. Kept in memory: a page reload brings back this list.
//   source  FORM (typed into the form), AI_SPEECH (spoken), AI_TEXT (typed to the assistant)
const SEED = [
  // [days ago, type, amount, account_id, category_id, note, source]
  [0, "EXPENSE", 30, 1, 4, "Morning milk", "AI_SPEECH"],
  [0, "EXPENSE", 20, 1, 1, "Tea", "AI_SPEECH"],
  [1, "EXPENSE", 180, 3, 1, "Dinner at hotel", "AI_SPEECH"],
  [1, "EXPENSE", 30, 1, 4, "", "FORM"],
  [1, "EXPENSE", 40, 1, 7, "Auto to temple", "AI_SPEECH"],
  [2, "EXPENSE", 1240, 2, 2, "Monthly provisions", "FORM"],
  [2, "INCOME", 18000, 2, 24, "Pension", "FORM"],
  [3, "EXPENSE", 380, 1, 9, "BP tablets", "AI_SPEECH"],
  [4, "EXPENSE", 500, 3, 8, "", "AI_SPEECH"],
  [4, "EXPENSE", 210, 1, 3, "Market", "AI_TEXT"],
  [5, "EXPENSE", 1860, 2, 6, "Electricity bill", "FORM"],
  [6, "EXPENSE", 240, 1, 1, "Lunch", "AI_SPEECH"],
  [6, "EXPENSE", 60, 1, 7, "Bus", "AI_TEXT"],
  [8, "EXPENSE", 860, 2, 2, "", "FORM"],
  [9, "EXPENSE", 320, 3, 1, "Family dinner", "AI_SPEECH"],
  [10, "EXPENSE", 120, 1, 9, "", "AI_SPEECH"],
  [12, "EXPENSE", 8000, 2, 5, "November rent", "FORM"],
  [15, "INCOME", 500, 1, 27, "From Meena", "AI_SPEECH"],
  [20, "EXPENSE", 600, 3, 8, "", "FORM"],
  [26, "EXPENSE", 2400, 3, 12, "Diwali dress", "AI_SPEECH"],
  [33, "INCOME", 18000, 2, 24, "Pension", "FORM"],
  [35, "EXPENSE", 1100, 2, 2, "Monthly provisions", "FORM"],
];

function daysAgo(n) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  const pad = (x) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export const transactions = SEED.map(([ago, type, amount, account_id, category_id, note, source], i) => ({
  id: i + 1,
  type,
  amount,
  date: daysAgo(ago),
  account_id,
  category_id,
  note,
  source,
}));
