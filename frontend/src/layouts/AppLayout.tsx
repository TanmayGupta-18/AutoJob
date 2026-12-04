import { useState } from "react";
import { Outlet } from "react-router-dom";
import { Sidebar, TopBar } from "../components";
import { useHealthStatus } from "../hooks";

export function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { data, loading } = useHealthStatus();

  const apiHealthy = loading ? null : Boolean(data?.api?.status === "ok");

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          onOpenMenu={() => setSidebarOpen(true)}
          apiHealthy={apiHealthy}
        />
        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
