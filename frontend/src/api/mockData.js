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

// Entries saved through the dummy API. Kept in memory, so a page reload clears them.
export const transactions = [];
