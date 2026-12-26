import { useMutation } from "@tanstack/react-query";
import {
  Bookmark,
  Database,
  Gauge,
  History,
  LayoutDashboard,
  type LucideIcon,
  Menu,
  MessageSquareText,
  Moon,
  Settings,
  Sun,
} from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet } from "react-router";
import { signOut } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { useWorkspaces } from "../auth/WorkspaceProvider";
import { Button, ErrorMessage, Select } from "../ui/forms";
import { ConnectionStatus } from "../ui/status";
import { useActiveConnection } from "./ActiveConnection";
import { Logo } from "./Logo";
import { setTheme, useTheme } from "./theme";

const LINKS: [string, string, LucideIcon][] = [
  ["/", "Home", LayoutDashboard],
  ["/ask", "Ask", MessageSquareText],
  ["/history", "History", History],
  ["/saved", "Saved", Bookmark],
  ["/connections", "Databases", Database],
  ["/evaluations", "Evaluations", Gauge],
  ["/settings", "Settings", Settings],
];

export function Shell() {
  const [isOpen, setIsOpen] = useState(false);
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[6rem_minmax(0,1fr)]">
      <aside className="border-line bg-surface max-lg:border-b lg:sticky lg:top-0 lg:h-screen lg:overflow-y-auto lg:border-r">
        <div className="flex h-14 items-center justify-between px-4 lg:justify-center lg:px-0">
          <Link to="/" aria-label="QueryGuard AI, home">
            <Logo compact />
          </Link>
          <Button
            kind="quiet"
            className="px-2 lg:hidden"
            aria-label="Menu"
            aria-expanded={isOpen}
            onClick={() => setIsOpen(!isOpen)}
          >
            <Menu size={20} aria-hidden />
          </Button>
        </div>
        <nav aria-label="Main" className={`p-2 lg:block ${isOpen ? "" : "hidden"}`}>
          {LINKS.map(([to, label, Icon]) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={() => setIsOpen(false)}
              className={({ isActive }) =>
                `mb-1 flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors lg:flex-col lg:gap-1 lg:px-1 lg:py-2.5 lg:text-xs ${isActive ? "bg-brand font-medium text-brand-ink" : "text-muted hover:bg-sunken hover:text-ink"}`
              }
            >
              <Icon size={20} aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="min-w-0">
        <TopBar />
        <main className="mx-auto max-w-7xl px-4 py-6 lg:px-8 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function TopBar() {
  const { user, setUser } = useAuth();
  const { all, current, select } = useWorkspaces();
  const { connections, active, select: selectConnection } = useActiveConnection();
  const theme = useTheme();
  const leave = useMutation({ mutationFn: signOut, onSuccess: () => setUser(null) });
  const other = theme === "dark" ? "light" : "dark";
  return (
    <header className="flex min-h-14 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2 text-sm lg:px-8">
      <label className="flex items-center gap-2">
        <span className="text-muted max-sm:sr-only">Workspace</span>
        <Select
          value={current.id}
          className="max-w-40 max-sm:max-w-28"
          onChange={(e) => select(e.target.value)}
        >
          {all.map((workspace) => (
            <option key={workspace.id} value={workspace.id}>
              {workspace.name}
            </option>
          ))}
        </Select>
      </label>
      {active && (
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-2">
            <span className="text-muted max-sm:sr-only">Database</span>
            <Select
              value={active.id}
              className="max-w-40 max-sm:max-w-28"
              onChange={(e) => selectConnection(e.target.value)}
            >
              {connections.map((connection) => (
                <option key={connection.id} value={connection.id}>
                  {connection.name}
                </option>
              ))}
            </Select>
          </label>
          <span className="flex max-sm:hidden">
            <ConnectionStatus status={active.status} />
          </span>
        </div>
      )}
      <div className="ml-auto flex items-center gap-2">
        <Button
          kind="quiet"
          className="px-2"
          aria-label={`Use the ${other} theme`}
          onClick={() => setTheme(other)}
        >
          {theme === "dark" ? <Sun size={18} aria-hidden /> : <Moon size={18} aria-hidden />}
        </Button>
        <Link to="/settings" className="max-w-32 truncate hover:underline max-sm:hidden">
          {user?.display_name}
        </Link>
        <Button onClick={() => leave.mutate()} disabled={leave.isPending}>
          Sign out
        </Button>
      </div>
      <ErrorMessage error={leave.error} />
    </header>
  );
}
