// "?react" (vite-plugin-svgr) turns each .svg file into a component, so the
// icon is inlined and follows the text colour of the tab it sits in.
import HomeIcon from "./assets/svgs/home.svg?react";
import ListIcon from "./assets/svgs/list.svg?react";
import VoiceIcon from "./assets/svgs/voice.svg?react"; // Talk to Vox
import PlusIcon from "./assets/svgs/plus.svg?react";
import WalletIcon from "./assets/svgs/wallet.svg?react";
import GearIcon from "./assets/svgs/gear.svg?react";
import LoanIcon from "./assets/svgs/loan.svg?react";
import MoreIcon from "./assets/svgs/more.svg?react";
import Home from "./pages/Home.jsx";
import Entries from "./pages/Entries.jsx";
import Speak from "./pages/Speak.jsx";
import EntryForm from "./pages/EntryForm.jsx";
import Accounts from "./pages/Accounts.jsx";
import AccountForm from "./pages/AccountForm.jsx";
import Settings from "./pages/Settings.jsx";
import Books from "./pages/Books.jsx";
import Family from "./pages/Family.jsx";
import TransferForm from "./pages/TransferForm.jsx";
import Loans from "./pages/Loans.jsx";
import LoanForm from "./pages/LoanForm.jsx";
import LoanDetail from "./pages/LoanDetail.jsx";
import AccountStatement from "./pages/AccountStatement.jsx";

// Single source of truth for the app's tabs: the router, the phone tab bar and
// the desktop sidebar are all built from this list. label (short, for the tab
// bar) and title (page heading) are keys into the i18n files.
export const ROUTES = [
  { id: "home", path: "/", label: "nav.home", title: "nav.home", Icon: HomeIcon, Page: Home },
  { id: "entries", path: "/entries", label: "nav.entries", title: "nav.entries", Icon: ListIcon, Page: Entries },
  { id: "speak", path: "/speak", label: "nav.speak", shortLabel: "nav.speakShort", title: "nav.speak", Icon: VoiceIcon, Page: Speak },
  // needs "write": hidden from someone who can only view the book
  { id: "add", path: "/add", label: "nav.add", title: "nav.addEntry", Icon: PlusIcon, Page: EntryForm, needs: "write" },
  { id: "accounts", path: "/accounts", label: "nav.accounts", title: "nav.accounts", Icon: WalletIcon, Page: Accounts },
  { id: "settings", path: "/settings", label: "nav.settings", title: "nav.settings", Icon: GearIcon, Page: Settings },
];

// Screens opened from inside a tab. They have no tab of their own; the tab
// they belong to stays highlighted because their path starts with its path.
export const SUB_ROUTES = [
  { id: "entry-edit", path: "/entries/:id/edit", title: "nav.editEntry", Page: EntryForm },
  { id: "account-new", path: "/accounts/new", title: "nav.addAccount", Page: AccountForm },
  { id: "account-edit", path: "/accounts/:id/edit", title: "nav.editAccount", Page: AccountForm },
  // money moved between accounts, and loans with people: both live under Accounts
  { id: "transfer", path: "/accounts/transfer", title: "nav.transfer", Page: TransferForm },
  { id: "transfer-edit", path: "/accounts/transfer/:id/edit", title: "nav.editTransfer", Page: TransferForm },
  { id: "loans", path: "/accounts/loans", label: "nav.loans", title: "nav.loans", Icon: LoanIcon, Page: Loans },
  { id: "loan-new", path: "/accounts/loans/new", title: "nav.addLoan", Page: LoanForm }, // before :id, for the page title
  { id: "loan-edit", path: "/accounts/loans/:id/edit", title: "nav.editLoan", Page: LoanForm },
  { id: "loan", path: "/accounts/loans/:id", title: "nav.loan", Page: LoanDetail },
  { id: "account", path: "/accounts/:id", title: "statement.title", Page: AccountStatement }, // after the fixed /accounts/... paths
  { id: "books", path: "/settings/books", title: "nav.books", Page: Books },
  { id: "family", path: "/settings/family", title: "nav.family", Page: Family },
];

const byId = Object.fromEntries(ROUTES.map((r) => [r.id, r]));

export const SPEAK = byId.speak;
export const SETTINGS = byId.settings;

// Phone: the last tab is "More", a sheet with the money screens that don't fit in
// the bar (Accounts, Loans). It is lit on any page under /accounts. Move money is not
// here: it is on the Accounts screen and the Add screen.
const subById = Object.fromEntries(SUB_ROUTES.map((r) => [r.id, r]));
export const MORE = {
  id: "more",
  label: "nav.more",
  Icon: MoreIcon,
  match: "/accounts", // every screen in the sheet lives under /accounts
  items: [
    { ...byId.accounts, hint: "nav.accountsHint" },
    { ...subById.loans, hint: "nav.loansHint" },
  ],
};

// Phone: bottom bar with Speak in the centre; Settings sits in the top bar.
export const TAB_BAR = [byId.home, byId.entries, byId.speak, byId.add, MORE];

// Desktop: Speak is the big button on top of the sidebar, the rest are listed below it.
// Loans has room here; on the phone it is reached from Accounts.
export const SIDE_NAV = [byId.home, byId.entries, byId.add, byId.accounts, SUB_ROUTES.find((r) => r.id === "loans"), byId.settings];
