// "?react" (vite-plugin-svgr) turns each .svg file into a component, so the
// icon is inlined and follows the text colour of the tab it sits in.
import HomeIcon from "./assets/svgs/home.svg?react";
import ListIcon from "./assets/svgs/list.svg?react";
import MicIcon from "./assets/svgs/mic.svg?react";
import PlusIcon from "./assets/svgs/plus.svg?react";
import WalletIcon from "./assets/svgs/wallet.svg?react";
import GearIcon from "./assets/svgs/gear.svg?react";
import Home from "./pages/Home.jsx";
import Entries from "./pages/Entries.jsx";
import Speak from "./pages/Speak.jsx";
import EntryForm from "./pages/EntryForm.jsx";
import Accounts from "./pages/Accounts.jsx";
import AccountForm from "./pages/AccountForm.jsx";
import Settings from "./pages/Settings.jsx";

// Single source of truth for the app's tabs: the router, the phone tab bar and
// the desktop sidebar are all built from this list.
export const ROUTES = [
  { id: "home", path: "/", label: "Home", title: "Home", Icon: HomeIcon, Page: Home },
  { id: "entries", path: "/entries", label: "Entries", title: "Entries", Icon: ListIcon, Page: Entries },
  { id: "speak", path: "/speak", label: "Speak", title: "Speak", Icon: MicIcon, Page: Speak },
  { id: "add", path: "/add", label: "Add", title: "Add entry", Icon: PlusIcon, Page: EntryForm },
  { id: "accounts", path: "/accounts", label: "Accounts", title: "Accounts", Icon: WalletIcon, Page: Accounts },
  { id: "settings", path: "/settings", label: "Settings", title: "Settings", Icon: GearIcon, Page: Settings },
];

// Screens opened from inside a tab. They have no tab of their own; the tab
// they belong to stays highlighted because their path starts with its path.
export const SUB_ROUTES = [
  { id: "entry-edit", path: "/entries/:id/edit", title: "Edit entry", Page: EntryForm },
  { id: "account-new", path: "/accounts/new", title: "Add account", Page: AccountForm },
  { id: "account-edit", path: "/accounts/:id/edit", title: "Edit account", Page: AccountForm },
];

const byId = Object.fromEntries(ROUTES.map((r) => [r.id, r]));

export const SPEAK = byId.speak;
export const SETTINGS = byId.settings;

// Phone: bottom bar with Speak in the centre; Settings sits in the top bar.
export const TAB_BAR = [byId.home, byId.entries, byId.speak, byId.add, byId.accounts];

// Desktop: Speak is the big button on top of the sidebar, the rest are listed below it.
export const SIDE_NAV = [byId.home, byId.entries, byId.add, byId.accounts, byId.settings];
